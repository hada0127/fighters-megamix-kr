#!/usr/bin/env python3
"""Inspect and rebuild FMM_DATA.DAT without changing untouched gzip streams.

Examples:
  python3 tools/fmm/archive.py list --exe work/files/1ST_READ.DAT --archive work/files/FMM_DATA.DAT
  python3 tools/fmm/archive.py extract --exe ... --archive ... --work work
  python3 tools/fmm/archive.py replace --exe ... --archive ... --chunk 341 --offset 9124 \
      --input replacement.bin --pointers data/fmm_pointers.csv \
      --limits data/fmm_limits.toml --out work/fmm/rebuilt.dat --exe-out work/fmm/exe.dat
"""
import argparse
import csv
import hashlib
import os
from pathlib import Path
import struct
import sys
import tomllib
import zlib

SECTOR = 2048
TABLE = 0x7D670
COUNT = 396
POINTER_BASE = 0x200000


def chunks(exe, archive, count=COUNT, table=TABLE):
    """Return sector ranges, rejecting an invalid or gapped chunk table."""
    if len(exe) < table + count * 4:
        raise ValueError('executable has no complete chunk table')
    entries = [struct.unpack_from('>HH', exe, table + i * 4) for i in range(count)]
    end = 0
    for sectors, start in entries:
        if start != end or start + sectors > 65535:
            raise ValueError('invalid chunk table at sector ' + str(end))
        end += sectors
    if end * SECTOR != len(archive):
        raise ValueError('chunk table does not cover archive')
    return [(start * SECTOR, (start + sectors) * SECTOR) for sectors, start in entries]


def streams(chunk):
    """Yield (offset, gzip length, uncompressed bytes) for every valid member."""
    pos = 0
    while True:
        pos = chunk.find(b'\x1f\x8b\x08', pos)
        if pos < 0:
            return
        try:
            decoder = zlib.decompressobj(31)
            raw = decoder.decompress(chunk[pos:]) + decoder.flush()
            if decoder.eof:
                size = len(chunk) - pos - len(decoder.unused_data)
                yield pos, size, raw
                pos += size
                continue
        except zlib.error:
            pass
        pos += 3


def gzip_bytes(raw):
    compressor = zlib.compressobj(9, zlib.DEFLATED, 31)
    return compressor.compress(raw) + compressor.flush()


def pointer_rows(path):
    with open(path, newline='') as f:
        rows = list(csv.DictReader(f))
    required = {'chunk', 'stream_offset', 'ptr_file', 'ptr_offset', 'ptr_kind', 'status'}
    if not rows or not required.issubset(rows[0]):
        raise ValueError('pointer CSV has missing columns or rows')
    return rows


def pointer_for(rows, chunk, offset):
    matches = [r for r in rows if int(r['chunk']) == chunk and
               int(r['stream_offset'], 0) == offset]
    if len(matches) != 1 or matches[0]['status'] != 'confirmed':
        raise ValueError(f'pointer unresolved for {chunk}:{offset}')
    row = matches[0]
    if row['ptr_kind'] not in ('abs_lwram', 'chunk_rel'):
        raise ValueError(f'unsupported pointer kind for {chunk}:{offset}')
    target = row['ptr_file']
    if target not in ('1ST_READ.DAT', 'FMM_DATA.DAT'):
        raise ValueError('unsupported pointer file: ' + target)
    base = POINTER_BASE if row['ptr_kind'] == 'abs_lwram' else 0
    return target, int(row['ptr_offset'], 0), base


def check_limits(path, chunk, old_compressed, new_compressed, old_raw, new_raw):
    """A growth needs an explicitly confirmed consumer and all three budgets."""
    if new_compressed <= old_compressed and new_raw <= old_raw:
        return
    if not path:
        raise ValueError('consumer limits missing for growing stream')
    with open(path, 'rb') as f:
        data = tomllib.load(f)
    matches = [r for r in data.get('consumer', []) if chunk in r.get('chunks', [])]
    if not matches or any(r.get('status') != 'confirmed' for r in matches):
        raise ValueError(f'consumer limit unresolved for chunk {chunk}')
    for r in matches:
        for key, size in (('max_compressed', new_compressed),
                          ('max_decompressed', new_raw), ('max_upload', new_raw)):
            if not isinstance(r.get(key), int) or size > r[key]:
                raise ValueError(f'{key} exceeded for chunk {chunk}')


def replace(exe, archive, chunk_id, offset, raw, rows=(), limits=None,
            force_move=False, count=COUNT, table=TABLE):
    """Replace one member within its existing chunk; return (exe, archive, new offset).

    Relocation uses zero-filled tail space and updates only a confirmed pointer.
    Chunk/file expansion belongs to the later G1 task.
    """
    spans = chunks(exe, archive, count, table)
    if not 0 <= chunk_id < len(spans):
        raise ValueError('invalid chunk id')
    lo, hi = spans[chunk_id]
    original = archive[lo:hi]
    members = {p: (size, body) for p, size, body in streams(original)}
    if offset not in members:
        raise ValueError(f'no gzip member at {chunk_id}:{offset}')
    old_size, old_raw = members[offset]
    packed = gzip_bytes(raw)
    check_limits(limits, chunk_id, old_size, len(packed), len(old_raw), len(raw))
    move = force_move or len(packed) > old_size
    out = bytearray(archive)
    exe_out = bytearray(exe)
    if not move:
        out[lo + offset:lo + offset + len(packed)] = packed
        out[lo + offset + len(packed):lo + offset + old_size] = b'\0' * (old_size - len(packed))
        return bytes(exe_out), bytes(out), offset
    ptr_file, ptr_offset, ptr_base = pointer_for(rows, chunk_id, offset)
    tail = len(original.rstrip(b'\0'))
    # The loader's stream access requires the original address parity.
    aligned_tail = tail + ((offset - tail) & 1)
    if aligned_tail + len(packed) <= len(original):
        new_offset = aligned_tail
    elif len(packed) + 2 <= old_size:
        # Sliding inside the existing slot still exercises the pointer path
        # and does not disturb adjacent raw data or gzip members.
        new_offset = offset + 2
    else:
        raise ValueError(f'chunk {chunk_id} has no room for relocation')
    target = exe_out if ptr_file == '1ST_READ.DAT' else out
    # The pointer value is chunk-relative in both known locations; the CSV
    # ptr_offset for FMM_DATA.DAT is an absolute archive file offset.
    expected = offset
    if ptr_offset < 0 or ptr_offset + 4 > len(target):
        raise ValueError('pointer offset outside file')
    old_ptr = struct.unpack_from('>I', target, ptr_offset)[0]
    if old_ptr != ptr_base + expected:
        raise ValueError('pointer expected value mismatch')
    if ptr_file == 'FMM_DATA.DAT' and any(
        ptr_offset < lo + start + size and ptr_offset + 4 > lo + start
        for start, size in ((offset, old_size), (new_offset, len(packed)))
    ):
        raise ValueError('pointer overlaps gzip member')
    out[lo + offset:lo + offset + old_size] = b'\0' * old_size
    out[lo + new_offset:lo + new_offset + len(packed)] = packed
    struct.pack_into('>I', target, ptr_offset, ptr_base + new_offset)
    return bytes(exe_out), bytes(out), new_offset


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=('list', 'extract', 'rebuild', 'replace'))
    ap.add_argument('--exe', required=True)
    ap.add_argument('--archive', required=True)
    ap.add_argument('--work', default=os.environ.get('FMM_WORK', 'work'))
    ap.add_argument('--chunk', type=int)
    ap.add_argument('--offset', type=lambda s: int(s, 0))
    ap.add_argument('--input')
    ap.add_argument('--pointers')
    ap.add_argument('--limits')
    ap.add_argument('--out')
    ap.add_argument('--exe-out')
    ap.add_argument('--force-move', action='store_true')
    a = ap.parse_args()
    exe = Path(a.exe).read_bytes()
    archive = Path(a.archive).read_bytes()
    spans = chunks(exe, archive)
    if a.action in ('list', 'extract'):
        root = Path(a.work) / 'fmm'
        if a.action == 'extract':
            root.mkdir(parents=True, exist_ok=True)
        count = 0
        for chunk_id, (lo, hi) in enumerate(spans):
            if a.action == 'extract':
                (root / f'{chunk_id:03d}.chunk').write_bytes(archive[lo:hi])
            for offset, size, raw in streams(archive[lo:hi]):
                count += 1
                print(f'{chunk_id},{offset},{size},{len(raw)},{hashlib.sha256(raw).hexdigest()}')
                if a.action == 'extract':
                    (root / f'{chunk_id:03d}_{offset:06d}.raw').write_bytes(raw)
        print(f'streams {count}', file=sys.stderr)
    elif a.action == 'rebuild':
        if not a.out:
            ap.error('rebuild requires --out')
        Path(a.out).write_bytes(b''.join(archive[lo:hi] for lo, hi in spans))
        print(f'chunks {len(spans)}')
    else:
        if None in (a.chunk, a.offset, a.input, a.out, a.exe_out):
            ap.error('replace requires --chunk --offset --input --out --exe-out')
        rows = pointer_rows(a.pointers) if a.pointers else ()
        new_exe, new_archive, new_offset = replace(
            exe, archive, a.chunk, a.offset, Path(a.input).read_bytes(),
            rows, a.limits, a.force_move)
        Path(a.out).write_bytes(new_archive)
        Path(a.exe_out).write_bytes(new_exe)
        print(f'new_offset {new_offset}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, zlib.error) as exc:
        sys.exit(f'archive: {exc}')
