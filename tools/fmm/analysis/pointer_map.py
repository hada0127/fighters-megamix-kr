#!/usr/bin/env python3
"""Classify how the game locates every FMM_DATA gzip stream; write data/fmm_pointers.csv.

usage: pointer_map.py EXE ARCHIVE INVENTORY OUTPUT
  EXE        source 1ST_READ.DAT       ARCHIVE    source FMM_DATA.DAT
  INVENTORY  csv with chunk,offset,gz columns (one row per gzip stream; 656 for the source)

Rules (addresses in docs/qa/A1.md; nothing heuristic is promoted):
  chunk_table    stream at offset 0 of a single-stream chunk: found through the chunk table only.
  abs_lwram      chunk loaded at 0x00200000; exactly one 4-aligned big-endian 0x00200000+offset
                 in EXE (chunks 340/341/344/349) or in the chunk itself (351).
  abs_vdp1       chunk 342 loaded at 0x05C63000 (VDP1 VRAM); exactly one 4-aligned 0x05C63000+offset in EXE.
  stage_seq_u16  stage chunk 275+2s loaded at 0x060A7000; the stream starts at the sum of the
                 preceding u16 fields of the stage header 0x060821E0+56*s in STAGE_WALK order.
                 ptr_offset is the stream's own compressed-size field.
Anything else is unresolved."""
import collections
import csv
import struct
import sys

TABLE = 0x7D670                 # chunk table {u16 sectors, u16 start} at 0x06081670
STAGE_HDR = 0x7E1E0             # 0x060821E0, 56 bytes per stage
STAGE_CHUNK = 0x7E020           # 0x06082020, 8 bytes per stage, first u16 = chunk
STAGES = 33
ABS_BASE = {340: 0x00200000, 341: 0x00200000, 344: 0x00200000, 349: 0x00200000,
            351: 0x00200000, 342: 0x05C63000}
# Header u16 index walked by the stage loader (0x0602F65C): (field, is_stream).
STAGE_WALK = [(13, 1), (16, 1), (10, 0), (15, 1), (18, 1), (12, 0), (14, 1), (17, 1), (11, 0),
              (25, 1), (21, 0), (19, 0), (26, 1)]


def aligned_hits(blob, word):
    out, pos = [], blob.find(word)
    while pos >= 0:
        if pos % 4 == 0:
            out.append(pos)
        pos = blob.find(word, pos + 1)
    return out


def stage_fields(exe):
    """{(chunk, stream offset): (exe offset of its size field, size)} from the stage headers."""
    out = {}
    for s in range(STAGES):
        chunk = struct.unpack_from('>H', exe, STAGE_CHUNK + 8 * s)[0]
        base = STAGE_HDR + 56 * s
        pos = 0
        for idx, is_stream in STAGE_WALK:
            size = struct.unpack_from('>H', exe, base + 2 * idx)[0]
            if is_stream and size:
                out[(chunk, pos)] = (base + 2 * idx, size)
            pos += size
    return out


def classify(exe, archive, rows):
    counts = collections.Counter(int(r['chunk']) for r in rows)
    stage = stage_fields(exe)
    for r in rows:
        chunk, offset, gz = int(r['chunk']), int(r['offset']), int(r['gz'])
        sectors, start = struct.unpack_from('>HH', exe, TABLE + 4 * chunk)
        if (chunk, offset) in stage:
            field, size = stage[(chunk, offset)]
            if size == gz:
                yield chunk, offset, '1ST_READ.DAT', hex(field), 'stage_seq_u16', 'confirmed'
                continue
        elif offset == 0 and counts[chunk] == 1:
            yield chunk, offset, '1ST_READ.DAT', hex(TABLE + 4 * chunk), 'chunk_table', 'confirmed'
            continue
        elif offset == 0 and chunk == 344:
            # first stream of the menu chunk: sits at the load address, never moved
            yield chunk, offset, '1ST_READ.DAT', hex(TABLE + 4 * chunk), 'chunk_table', 'confirmed'
            continue
        elif chunk in ABS_BASE:
            word = struct.pack('>I', ABS_BASE[chunk] + offset)
            kind = 'abs_vdp1' if chunk == 342 else 'abs_lwram'
            if chunk == 351:
                blob = archive[start * 2048:(start + sectors) * 2048]
                hits = aligned_hits(blob, word)
                if len(hits) == 1 and not aligned_hits(exe, word):
                    yield chunk, offset, 'FMM_DATA.DAT', hex(start * 2048 + hits[0]), kind, 'confirmed'
                    continue
            else:
                hits = aligned_hits(exe, word)
                if len(hits) == 1:
                    yield chunk, offset, '1ST_READ.DAT', hex(hits[0]), kind, 'confirmed'
                    continue
        yield chunk, offset, '', '', 'unknown', 'unresolved'


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    exe = open(sys.argv[1], 'rb').read()
    archive = open(sys.argv[2], 'rb').read()
    rows = list(csv.DictReader(open(sys.argv[3], newline='')))
    out = list(classify(exe, archive, rows))
    with open(sys.argv[4], 'w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(('chunk', 'stream_offset', 'ptr_file', 'ptr_offset', 'ptr_kind', 'status'))
        w.writerows(out)
    c = collections.Counter((row[4], row[5]) for row in out)
    print(len(out), 'rows', dict(sorted(c.items())))
    return 0 if all(row[5] == 'confirmed' for row in out) else 1


if __name__ == '__main__':
    sys.exit(main())
