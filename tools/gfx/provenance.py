#!/usr/bin/env python3
"""Which menu cel sources (descriptors.py rows) and raw UI chunks sit in VDP2 / VDP1 VRAM of savestates.

usage: provenance.py --files DIR --descriptors CSV --state S [--state S ...] [--json OUT]

A source counts as present when at least half of its 32-byte probes (one per cel that has 8 or more
distinct byte values; plain cels prove nothing) occur in that VRAM. Raw chunks 346 347 348 350 352 are
probed per 2 KiB block. VDP1 0x63000-0x7B000 is blanked first: chunk 342 is stored there (A1), so its own
bytes are storage, not a consumer. Prints one line per state and source:
  <state> <source> <vram> <hits>/<probes> [<first VRAM offset>]
Sources: 'desc:<address>' (cels of that descriptor) and 'raw:<chunk>@<block offset>'."""
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import descriptors  # noqa: E402

RAW_CHUNKS = (346, 347, 348, 350, 352)
VDP1_342 = (0x63000, 0x7B000)


def section(path, name, var):
    """Bytes of one savestate variable in hardware (big-endian u16) order."""
    with open(path, 'rb') as f:
        b = f.read()
    p = 32
    while p + 36 <= len(b):
        sec = b[p:p + 32].split(b'\0')[0]
        size = int.from_bytes(b[p + 32:p + 36], 'little')
        p += 36
        end = p + size
        while sec == name and p < end:
            n = b[p]
            key = b[p + 1:p + 1 + n]
            sz = int.from_bytes(b[p + 1 + n:p + 5 + n], 'little')
            if key == var:
                d = b[p + 5 + n:p + 5 + n + sz]
                return b''.join(d[i + 1:i + 2] + d[i:i + 1] for i in range(0, len(d), 2))
            p += 5 + n + sz
        p = end
    raise ValueError(f'{path}: no {name.decode()}/{var.decode()}')


def probes(data):
    """[(offset, 32 bytes)] of every cel with 8+ distinct byte values."""
    return [(o, data[o:o + 32]) for o in range(0, len(data) - 31, 32) if len(set(data[o:o + 32])) >= 8]


def sources(files, desc_csv):
    """{name: [(offset, probe)]} for descriptor cels and raw chunk blocks."""
    exe, chunks = descriptors.load_chunks(files)
    spans = {c: descriptors.gzip_spans(d) if c != 'exe' else {} for c, d in chunks.items()}
    out = {}
    with open(desc_csv) as f:
        for r in csv.DictReader(f):
            if not (r['src_chunk'].isdigit() or r['src_chunk'] == 'exe'):
                continue
            c = int(r['src_chunk']) if r['src_chunk'].isdigit() else 'exe'
            off, size = int(r['src_offset']), int(r['size'])
            data = descriptors.stream_at(chunks[c], spans[c], off)[1][:size]
            p = probes(data)
            if p:
                out[f"desc:{r['desc']}"] = p
    fmm = open(os.path.join(files, 'FMM_DATA.DAT'), 'rb').read()
    ranges = descriptors.archive.chunks(exe, fmm)
    for c in RAW_CHUNKS:
        data = fmm[ranges[c][0]:ranges[c][1]]
        for b in range(0, len(data), 2048):
            p = probes(data[b:b + 2048])
            if p:
                out[f'raw:{c}@{b}'] = p
    return out


def present(src, mem):
    hits = [mem.find(p) for _, p in src]
    found = [h for h in hits if h >= 0]
    return len(found), len(src), (min(found) if found else -1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--files', required=True)
    ap.add_argument('--descriptors', required=True)
    ap.add_argument('--state', action='append', required=True)
    ap.add_argument('--json')
    a = ap.parse_args()
    src = sources(a.files, a.descriptors)
    result = {}
    for st in a.state:
        vdp1 = bytearray(section(st, b'VDP1', b'VRAM'))
        vdp1[VDP1_342[0]:VDP1_342[1]] = bytes(VDP1_342[1] - VDP1_342[0])
        mems = {'vdp2': section(st, b'VDP2', b'VRAM'), 'vdp1': bytes(vdp1)}
        rows = []
        for name, p in src.items():
            for vname, mem in mems.items():
                h, n, first = present(p, mem)
                if h * 2 >= n:
                    rows.append([name, vname, h, n, first])
                    print(f'{st} {name} {vname} {h}/{n} {first:#x}')
        result[st] = rows
    if a.json:
        with open(a.json, 'w') as f:
            json.dump(result, f, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
