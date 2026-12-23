#!/usr/bin/env python3
"""List the menu cel descriptors, their map streams and the screen tables that use them (static, from the disc files).

usage: descriptors.py --files DIR --out CSV
  DIR = extracted disc files (1ST_READ.DAT, FMM_DATA.DAT).

Formats (docs/qa/A1b.md, P2.md):
  descriptor   {u32 id<<16, u32 size, u32 map-list ptr, u32 src}; the map list is the u32 pointers from
               the map-list ptr up to the descriptor itself. src / map pointers are load addresses:
               LWRAM 0x00200000 + offset (chunks 340 341 344 347 349 351 share it), VDP1 0x05C63000 + offset (342),
               or 0x06004000 + offset inside 1ST_READ.DAT itself (chunk 'exe').
  screen table {u32 descriptor ptr, u32 bank<<16} pairs, read until the first pair that is not one.
  map stream   {u16 w, u16 h, w*h u16 cel number relative to the descriptor's cels}, raw or gzip.
Descriptors are found in 1ST_READ.DAT and inside chunk 351 (which carries its own, A1).
A LWRAM address is ambiguous; the chunk is the candidate in which src is a gzip stream start or raw bytes
outside any gzip stream, and every map pointer is a valid map stream (dimensions and cel numbers fit).
Rows whose chunk stays ambiguous or invalid are written with chunk 'unresolved' and the candidates.

Output columns: desc, where, id, size, src_chunk, src_offset, src_kind(gzip|raw), maps (chunk:offset:w:h;...),
max_cel, tables (screen table address/bank;...), note."""
import argparse
import csv
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'fmm'))
import archive  # noqa: E402

EXE_BASE = 0x06004000
LWRAM, VDP1 = 0x00200000, 0x05C63000
LWRAM_CHUNKS = (340, 341, 344, 347, 349, 351)
VDP1_CHUNKS = (342,)
MOVE_LIST_DESC = (0x06084264, 0x06084264 + 44 * 20)  # move-list descriptors (P3), cataloged per character chunk


def load_chunks(files):
    with open(os.path.join(files, '1ST_READ.DAT'), 'rb') as f:
        exe = f.read()
    with open(os.path.join(files, 'FMM_DATA.DAT'), 'rb') as f:
        fmm = f.read()
    ranges = archive.chunks(exe, fmm)
    want = LWRAM_CHUNKS + VDP1_CHUNKS
    out = {c: fmm[ranges[c][0]:ranges[c][1]] for c in want}
    out['exe'] = exe  # cels kept in the executable itself (loading screen)
    return exe, out


def gzip_spans(chunk):
    """{start: (end, raw bytes)} of every gzip stream in the chunk (call only for FMM chunks)."""
    return {start: (start + size, raw) for start, size, raw in archive.streams(chunk)}


def stream_at(chunk, spans, off):
    """('gzip'|'raw', bytes from off) or None when off falls inside a gzip stream body."""
    if off in spans:
        return 'gzip', spans[off][1]
    if any(s < off < e for s, (e, _) in spans.items()):
        return None
    return 'raw', chunk[off:]


def map_dims(data, cels):
    """(w, h, max cel) if data starts with a map stream whose cel numbers fit, else None."""
    if len(data) < 4:
        return None
    w, h = struct.unpack_from('>HH', data)
    if not (1 <= w <= 128 and 1 <= h <= 128) or len(data) < 4 + 2 * w * h:
        return None
    vals = struct.unpack_from(f'>{w * h}H', data, 4)
    top = max(v & 0x3FF for v in vals)
    return (w, h, top) if top < cels else None


def find_descriptors(mem, base, lo, hi):
    """{address: (id, size, map ptrs, src)} for descriptor-shaped words in mem (loaded at base)."""
    out = {}
    for o in range(0, len(mem) - 15, 4):
        w0, w1, w2, w3 = struct.unpack_from('>4I', mem, o)
        a = base + o
        if w0 & 0xFFFF or not 1 <= w0 >> 16 <= 0x40 or not (0 < w1 < 0x40000 and w1 % 32 == 0):
            continue
        in_exe = base == EXE_BASE and lo <= w3 < hi
        if not (LWRAM <= w3 < LWRAM + 0x40000 or VDP1 <= w3 < VDP1 + 0x18000 or in_exe) or not lo <= w2 <= a:
            continue
        maps = [struct.unpack_from('>I', mem, m - base)[0] for m in range(w2, a, 4)]
        out[a] = (w0 >> 16, w1, maps, w3)
    return out


def find_tables(mem, base, descs):
    """{table address: [(descriptor, bank)]}."""
    def pair(o):
        d, b = struct.unpack_from('>II', mem, o)
        return (d, b >> 16) if d in descs and b & 0xFFFF == 0 and b >> 16 < 8 else None
    out, o = {}, 0
    while o + 8 <= len(mem):
        if pair(o):
            start, rows = o, []
            while o + 8 <= len(mem) and pair(o):
                rows.append(pair(o))
                o += 8
            out[base + start] = rows
        else:
            o += 4
    return out


def resolve(desc, chunks, spans):
    """[(score, chunk, src kind, maps [(offset, w, h)], max cel)] for every chunk where src and all map pointers land
    on a stream start or raw bytes. score 2 = every map has a valid {w, h} header, 1 = some maps are headerless
    (w = h = 0; their size is set by code, not by the stream)."""
    _, size, maps, src = desc
    base, cands = ((EXE_BASE, ('exe',)) if src >= EXE_BASE else (VDP1, VDP1_CHUNKS) if src >= VDP1
                   else (LWRAM, LWRAM_CHUNKS))
    out = []
    for c in cands:
        data, sp = chunks[c], spans[c]
        s = stream_at(data, sp, src - base) if src - base < len(data) else None
        if not s or len(s[1]) < 32:
            continue
        found, top, score = [], -1, 2
        for m in maps:
            if base != EXE_BASE and EXE_BASE <= m < EXE_BASE + 0x100000:  # map data kept in the executable (341@0)
                found.append((f'exe{m:08x}', 0, 0))
                score = 1
                continue
            mb = EXE_BASE if m >= EXE_BASE else VDP1 if m >= VDP1 else LWRAM
            ms = stream_at(data, sp, m - mb) if mb == base and 0 <= m - mb < len(data) else None
            if not ms:
                found = None
                break
            dims = map_dims(ms[1], size // 32)
            if dims:
                found.append((m - mb, dims[0], dims[1]))
                top = max(top, dims[2])
            else:
                found.append((m - mb, 0, 0))
                score = 1
        if found is not None:
            out.append((score, c, s[0], found, top))
    return out


def pick(cands, context):
    """The single best candidate, using the chunks of the descriptor's screen tables to break ties; else None."""
    if not cands:
        return None
    best = max(r[0] for r in cands)
    top = [r for r in cands if r[0] == best]
    if len(top) > 1:
        top = [r for r in top if r[1] in context]
    return top[0] if len(top) == 1 else None


def rows(files):
    exe, chunks = load_chunks(files)
    spans = {c: gzip_spans(d) if c != 'exe' else {} for c, d in chunks.items()}
    exe_end = EXE_BASE + len(exe)
    descs = {a: ('1ST_READ.DAT', d) for a, d in find_descriptors(exe, EXE_BASE, EXE_BASE, exe_end).items()}
    tables = find_tables(exe, EXE_BASE, {a for a in descs})
    in351 = find_descriptors(chunks[351], LWRAM, LWRAM, LWRAM + len(chunks[351]))
    descs.update({a: ('FMM:351', d) for a, d in in351.items()})
    tables.update(find_tables(chunks[351], LWRAM, set(in351)))
    cands = {a: ([r for r in resolve(d, chunks, spans) if r[1] == 351] if w == 'FMM:351' else resolve(d, chunks, spans))
             for a, (w, d) in descs.items()}
    # chunk of a screen table = chunks of its descriptors that resolve without ambiguity
    table_chunks = {t: {pick(cands[d], ())[1] for d, _ in rs if pick(cands[d], ())} for t, rs in tables.items()}
    used = {}
    for t, rs in tables.items():
        for d, b in rs:
            used.setdefault(d, []).append((t, b))
    for a in sorted(descs, key=lambda k: (descs[k][0], k)):
        where, d = descs[a]
        did, size, maps, src = d
        row = {'desc': f'{a:08x}', 'where': where, 'id': did, 'size': size,
               'tables': ';'.join(f'{t:08x}/{b}' for t, b in used.get(a, []))}
        if where == '1ST_READ.DAT' and MOVE_LIST_DESC[0] <= a < MOVE_LIST_DESC[1]:
            row.update(src_chunk='movelist', src_offset=f'{src:#x}', src_kind='', maps='', max_cel='',
                       note='move-list name/condition descriptor (per character chunk, P3)')
            yield row
            continue
        context = set().union(*(table_chunks[t] for t, _ in used.get(a, []))) if used.get(a) else set()
        r = pick(cands[a], context)
        base = EXE_BASE if src >= EXE_BASE else VDP1 if src >= VDP1 else LWRAM
        if r:
            score, c, kind, found, top = r
            row.update(src_chunk=c, src_offset=src - base, src_kind=kind,
                       maps=';'.join(f'{o}:{w}:{h}' if isinstance(o, str) else f'{c}:{o}:{w}:{h}' for o, w, h in found), max_cel=top if top >= 0 else '',
                       note='' if score == 2 else 'headerless map(s)')
        else:
            row.update(src_chunk='unresolved', src_offset=f'{src:#x}', src_kind='', maps='', max_cel='',
                       note='candidates ' + ','.join(str(x[1]) for x in cands[a]) if cands[a] else 'no candidate chunk')
        yield row


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--files', required=True)
    p.add_argument('--out', required=True)
    a = p.parse_args()
    cols = ['desc', 'where', 'id', 'size', 'src_chunk', 'src_offset', 'src_kind', 'maps', 'max_cel', 'tables', 'note']
    out = list(rows(a.files))
    with open(a.out, 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(out)
    bad = sum(r['src_chunk'] == 'unresolved' for r in out)
    print(f'descriptors {len(out)} unresolved {bad}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
