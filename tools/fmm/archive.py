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
# Pointer kinds of data/fmm_pointers.csv (docs/qa/A1.md):
#   abs_lwram / abs_vdp1 / chunk_rel: u32 = base + stream offset, stream may move;
#   chunk_table: offset-0 stream found by the chunk table only, never moves;
#   stage_seq_u16: start = sum of earlier stage-header u16 sizes, resize shifts the rest.
POINTER_BASES = {'abs_lwram': POINTER_BASE, 'abs_vdp1': 0x05C63000, 'chunk_rel': 0}
POINTER_KINDS = (*POINTER_BASES, 'chunk_table', 'stage_seq_u16')
STAGE_HEADER = 0x060821E0 - 0x06004000  # 1ST_READ.DAT offset of the 56-byte header table
STAGE_FIRST, STAGE_LAST = 275, 339       # stage s uses chunk 275 + 2s
STAGE_ORDER = (13, 16, 10, 15, 18, 12, 14, 17, 11, 25, 21, 19, 26)  # u16 indices, walk order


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
    """Return (ptr_kind, ptr_file, ptr_offset) of the confirmed record for one stream."""
    matches = [r for r in rows if int(r['chunk']) == chunk and
               int(r['stream_offset'], 0) == offset]
    if len(matches) != 1 or matches[0]['status'] != 'confirmed':
        raise ValueError(f'pointer unresolved for {chunk}:{offset}')
    row = matches[0]
    if row['ptr_kind'] not in POINTER_KINDS:
        raise ValueError(f'unsupported pointer kind for {chunk}:{offset}')
    target = row['ptr_file']
    if target not in ('1ST_READ.DAT', 'FMM_DATA.DAT'):
        raise ValueError('unsupported pointer file: ' + target)
    return row['ptr_kind'], target, int(row['ptr_offset'], 0)


def consumers(path, chunk):
    """Consumer entries of the limits file that list the chunk; None without a file."""
    if not path:
        return None
    with open(path, 'rb') as f:
        data = tomllib.load(f)
    return [r for r in data.get('consumer', []) if chunk in r.get('chunks', [])]


def check_limits(entries, chunk, chunk_len, old_compressed, new_compressed, old_raw, new_raw):
    """Growth needs confirmed consumers. Compressed bytes are bounded per chunk read
    (max_compressed); decompressed growth is refused while any consumer of the chunk
    is unresolved or gives 0 for max_decompressed/max_upload."""
    if new_compressed <= old_compressed and new_raw <= old_raw:
        return
    if entries is None:
        raise ValueError('consumer limits missing for growing stream')
    confirmed = [r for r in entries if r.get('status') == 'confirmed']
    if not confirmed:
        raise ValueError(f'consumer limit unresolved for chunk {chunk}')
    if new_compressed > old_compressed:
        if not any(r.get('max_compressed') for r in confirmed):
            raise ValueError(f'consumer limit unresolved for chunk {chunk}')
        for r in entries:
            if r.get('max_compressed') and chunk_len > r['max_compressed']:
                raise ValueError(f'max_compressed exceeded for chunk {chunk}')
    if new_raw > old_raw:
        for r in entries:
            if r.get('status') != 'confirmed':
                raise ValueError(f"decompressed growth forbidden for chunk {chunk}: "
                                 f"consumer {r.get('name')} unresolved")
        for r in entries:
            for key in ('max_decompressed', 'max_upload'):
                if not isinstance(r.get(key), int) or new_raw > r[key]:
                    raise ValueError(f'{key} exceeded for chunk {chunk}')


def stream_align(entries):
    """Required start alignment of a moved stream (2 when no limits file is given)."""
    if entries is None:
        return 2
    return max((r.get('stream_align', 1) for r in entries), default=2)


def relocate(exe_out, out, lo, original, chunk_id, offset, old_size, packed,
             kind, ptr_file, ptr_offset, align):
    """Move a stream reached through an absolute or chunk-relative u32 pointer."""
    tail = len(original.rstrip(b'\0'))
    aligned_tail = -(-tail // align) * align
    if offset % align:
        raise ValueError(f'stream {chunk_id}:{offset} breaks stream_align {align}')
    if aligned_tail + len(packed) <= len(original):
        new_offset = aligned_tail
    elif len(packed) + align <= old_size:
        # Sliding inside the existing slot still exercises the pointer path
        # and does not disturb adjacent raw data or gzip members.
        new_offset = offset + align
    else:
        raise ValueError(f'chunk {chunk_id} has no room for relocation')
    target = exe_out if ptr_file == '1ST_READ.DAT' else out
    # The pointer value is base + chunk offset; the CSV ptr_offset for
    # FMM_DATA.DAT is an absolute archive file offset.
    base = POINTER_BASES[kind]
    if ptr_offset < 0 or ptr_offset + 4 > len(target):
        raise ValueError('pointer offset outside file')
    if struct.unpack_from('>I', target, ptr_offset)[0] != base + offset:
        raise ValueError('pointer expected value mismatch')
    if ptr_file == 'FMM_DATA.DAT' and any(
        ptr_offset < lo + start + size and ptr_offset + 4 > lo + start
        for start, size in ((offset, old_size), (new_offset, len(packed)))
    ):
        raise ValueError('pointer overlaps gzip member')
    out[lo + offset:lo + offset + old_size] = b'\0' * old_size
    out[lo + new_offset:lo + new_offset + len(packed)] = packed
    struct.pack_into('>I', target, ptr_offset, base + new_offset)
    return new_offset


def grow_chunk_table(out, lo, original, chunk_id, offset, old_size, packed):
    """An offset-0 stream has no pointer: it can only grow into zero bytes that
    end the chunk."""
    end = offset + len(packed)
    if end > len(original) or any(original[offset + old_size:]):
        raise ValueError(f'chunk {chunk_id} has no room for chunk_table stream {offset}')
    out[lo + offset:lo + end] = packed
    return offset


def resize_stage(exe_out, out, lo, original, chunk_id, offset, old_size, packed, ptr_offset):
    """Rewrite a stage stream's u16 size field and shift the rest of the walk.

    The walker 0x0602F65C advances by the header fields in STAGE_ORDER, so a
    stream starts at the sum of the fields before it (docs/qa/A1.md). Bytes past
    the last field are not walked and absorb the size change."""
    if not STAGE_FIRST <= chunk_id <= STAGE_LAST or (chunk_id - STAGE_FIRST) % 2:
        raise ValueError(f'chunk {chunk_id} is not a stage chunk')
    header = STAGE_HEADER + 56 * ((chunk_id - STAGE_FIRST) // 2)
    fields = [struct.unpack_from('>H', exe_out, header + 2 * i)[0] for i in STAGE_ORDER]
    index = (ptr_offset - header) // 2
    if (ptr_offset - header) % 2 or index not in STAGE_ORDER:
        raise ValueError(f'stage field {ptr_offset:#x} is not walked for chunk {chunk_id}')
    k = STAGE_ORDER.index(index)
    if sum(fields[:k]) != offset or fields[k] != old_size:
        raise ValueError('pointer expected value mismatch')
    if len(packed) > 0xFFFF:
        raise ValueError(f'stage size field exceeded for {chunk_id}:{offset}')
    end = sum(fields)
    walked = original[:offset] + packed + original[offset + old_size:end]
    if len(walked) > len(original):
        raise ValueError(f'chunk {chunk_id} has no room for stage stream {offset}')
    out[lo:lo + len(walked)] = walked
    if len(walked) < end:
        out[lo + len(walked):lo + end] = b'\0' * (end - len(walked))
    struct.pack_into('>H', exe_out, ptr_offset, len(packed))
    return offset


def replace(exe, archive, chunk_id, offset, raw, rows=(), limits=None,
            force_move=False, count=COUNT, table=TABLE):
    """Replace one member within its existing chunk; return (exe, archive, new offset).

    A stream that fits its slot is written in place. Otherwise (or with
    force_move) its confirmed pointer record decides how it moves; see
    POINTER_KINDS. Chunk/file expansion belongs to the later G1 task.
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
    entries = consumers(limits, chunk_id)
    check_limits(entries, chunk_id, hi - lo, old_size, len(packed), len(old_raw), len(raw))
    out = bytearray(archive)
    exe_out = bytearray(exe)
    if not force_move and len(packed) <= old_size:
        out[lo + offset:lo + offset + len(packed)] = packed
        out[lo + offset + len(packed):lo + offset + old_size] = b'\0' * (old_size - len(packed))
        return bytes(exe_out), bytes(out), offset
    kind, ptr_file, ptr_offset = pointer_for(rows, chunk_id, offset)
    if kind == 'chunk_table':
        if force_move:
            raise ValueError(f'chunk_table stream {chunk_id}:{offset} cannot move')
        new_offset = grow_chunk_table(out, lo, original, chunk_id, offset, old_size, packed)
    elif kind == 'stage_seq_u16':
        if ptr_file != '1ST_READ.DAT':
            raise ValueError('unsupported pointer file: ' + ptr_file)
        new_offset = resize_stage(exe_out, out, lo, original, chunk_id, offset, old_size,
                                  packed, ptr_offset)
    else:
        new_offset = relocate(exe_out, out, lo, original, chunk_id, offset, old_size, packed,
                              kind, ptr_file, ptr_offset, stream_align(entries))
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
