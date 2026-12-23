#!/usr/bin/env python3
"""Read the training-mode move lists of Fighters Megamix (format: docs/qa/P3.md).

Examples:
  python3 tools/pausecmd/movelist.py table --exe work/files/1ST_READ.DAT --fmm work/fmm
  python3 tools/pausecmd/movelist.py dump --exe work/files/1ST_READ.DAT --fmm work/fmm --char 16
  python3 tools/pausecmd/movelist.py dump ... --char 16 --png work/evidence/P3/names16.png  (needs PIL)
"""
import argparse
from pathlib import Path
import struct

BASE = 0x06004000          # 1ST_READ.DAT load address
LOAD = 0x00224000          # LWRAM address the move chunk is loaded to (0x0602EBB8)
TABLE, SECTOR = 0x06081670, 2048   # chunk table of FMM_DATA.DAT: {u16 sectors, u16 start} per chunk
CHARS = 0x06081CA8         # 32 records x 28 bytes, u16 field 7 = move chunk (0xFFFF = none)
OBJS = 0x0608BED4          # u32[32] per-character list object (0 = none)
FLAGS = 0x0608BFD4         # u32[32][2] flag array pointers (two lists, selected by 0x0609FB5C)
RECS = 0x0608C0D4          # u32[32] 4-byte record array pointer (meaning unknown)
# Character index order (the game's name list runs downward from 0x06036360).
FIGHTERS = ('GRACE', 'BAHN', 'RAXEL', 'TOKIO', 'SANMAN', 'JANE', 'CANDY', 'PICKY', 'MAHLER',
            'DEKU', 'KUMACHAN', 'BEAN', 'BARK', 'URABAHN', 'HORNET', 'B.M.', 'AKIRA', 'PAI',
            'LAU', 'WOLF', 'JEFFRY', 'KAGE', 'SARAH', 'JACKY', 'SHUN', 'LION', 'DURAL',
            'KIDS AKIRA', 'KIDS SARAH', 'SIBA', 'RENTAHERO', 'JANET')
NAME_MAP = 3 * 48 * 2      # one name: 3 rows x 48 cells of u16 tile index
# Input tokens as the training screen draws them (docs/qa/T2m.md); (x) = hold, else tap (docs/qa/C1b.md).
TOKENS = {0x61: '↙', 0x62: '↓', 0x63: '↘', 0x64: '←', 0x65: '→', 0x66: '↖', 0x67: '↑', 0x68: '↗', 0x69: '(↙)',
          0x6A: '(↓)', 0x6B: '(↘)', 0x6C: '(←)', 0x6D: '(→)', 0x6F: '(↑)', 0x70: '(↗)', 0x71: '+', 0x72: 'P',
          0x73: 'K', 0x74: 'D', 0x76: 'or', 0x77: 'release'}


def u32(exe, addr):
    return struct.unpack_from('>I', exe, addr - BASE)[0]


def read_chunk(exe, fmm, number):
    """Chunk bytes from an extracted folder (path) or from FMM_DATA.DAT itself (bytes)."""
    if isinstance(fmm, bytes):
        sectors, start = struct.unpack_from('>HH', exe, TABLE + 4 * number - BASE)
        return fmm[start * SECTOR:(start + sectors) * SECTOR]
    return (Path(fmm) / f'{number:03d}.chunk').read_bytes()


def flag_list(chunk, ptr):
    off = ptr - LOAD
    return list(chunk[off:chunk.index(b'\xff', off)])


def character(exe, fmm, c):
    """Return the move-list facts of character c ('chunk' is None when it has no list)."""
    chunk_no = struct.unpack_from('>H', exe, CHARS + 28 * c + 14 - BASE)[0]
    obj = u32(exe, OBJS + 4 * c)
    name = FIGHTERS[c]
    if chunk_no == 0xFFFF or obj == 0:
        return {'char': c, 'name': name, 'chunk': None}
    chunk = read_chunk(exe, fmm, chunk_no)
    rec1, rec2 = u32(exe, obj) - 4, u32(exe, obj + 8) - 4   # descriptor records (set 1 / set 2)
    desc = lambda r: {'maps': u32(exe, r) - LOAD, 'tile_bytes': u32(exe, r + 8),
                      'tiles': u32(exe, r + 16) - LOAD}
    f1, f2 = u32(exe, FLAGS + 8 * c), u32(exe, FLAGS + 8 * c + 4)
    n = (f1 - LOAD) // 4
    ptrs = struct.unpack_from(f'>{n}I', chunk, 0)
    inputs = [chunk[p - LOAD:chunk.index(b'\0', p - LOAD)] for p in ptrs]
    return {'char': c, 'name': name, 'chunk': chunk_no, 'data': chunk, 'n': n,
            'rec1': (rec1 - 0x06084264) // 20, 'names': desc(rec1), 'conds': desc(rec2),
            'flags': [flag_list(chunk, f1)] + ([flag_list(chunk, f2)] if f2 != f1 else []),
            'records': u32(exe, RECS + 4 * c) - LOAD, 'inputs': inputs}


def decode(tokens):
    return ' '.join(TOKENS.get(t, f'{t:02x}') for t in tokens)


def table(exe, fmm):
    print('char name        chunk rec moves listed(list0/list1) name_tiles cond_tiles')
    for c in range(32):
        m = character(exe, fmm, c)
        if m['chunk'] is None:
            print(f'{c:4d} {m["name"]:<11} -     -   -     none (0xFFFF, no list object)')
            continue
        listed = '/'.join(str(sum(1 for f in fl if f)) for fl in m['flags'])
        print(f'{c:4d} {m["name"]:<11} {m["chunk"]:<5d} {m["rec1"]:<3d} {m["n"]:<5d} {listed:<20}'
              f' {m["names"]["tile_bytes"] // 32:<10d} {m["conds"]["tile_bytes"] // 32}')


def dump(exe, fmm, c, png):
    m = character(exe, fmm, c)
    if m['chunk'] is None:
        print(f'char {c} {m["name"]}: no move list')
        return
    print(f'char {c} {m["name"]} chunk {m["chunk"]} moves {m["n"]} '
          f'name tiles @{m["names"]["tiles"]:#x} ({m["names"]["tile_bytes"] // 32}) '
          f'name maps @{m["names"]["maps"]:#x} cond tiles @{m["conds"]["tiles"]:#x} '
          f'({m["conds"]["tile_bytes"] // 32}) cond maps @{m["conds"]["maps"]:#x} '
          f'records @{m["records"]:#x}')
    for k, raw in enumerate(m['inputs']):
        flags = ' '.join(str(fl[k]) for fl in m['flags'])
        print(f'{k:3d} flags {flags:<5} input {raw.hex(" "):<40} ({decode(raw)})')
    if png:
        render(m, png)


def render(m, out):
    """Draw every move name with the chunk's own tiles (names only, colours 0/1/2)."""
    from PIL import Image
    d, t0, m0 = m['data'], m['names']['tiles'], m['names']['maps']
    pal = [(0, 0, 0), (255, 255, 255), (120, 120, 120)] + [(255, 0, 0)] * 13
    img = Image.new('RGB', (48 * 8, m['n'] * 26))
    px = img.load()
    for k in range(m['n']):
        cells = struct.unpack_from('>144H', d, m0 + NAME_MAP * k)
        for i, t in enumerate(cells):
            for y in range(8):
                for x in range(8):
                    b = d[t0 + t * 32 + y * 4 + x // 2]
                    px[(i % 48) * 8 + x, k * 26 + (i // 48) * 8 + y] = pal[b >> 4 if x % 2 == 0 else b & 15]
    img.save(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('cmd', choices=['table', 'dump'])
    ap.add_argument('--exe', required=True)
    ap.add_argument('--fmm', required=True, help='folder of NNN.chunk from tools/fmm/archive.py extract')
    ap.add_argument('--char', type=int)
    ap.add_argument('--png')
    a = ap.parse_args()
    exe = Path(a.exe).read_bytes()
    if a.cmd == 'table':
        table(exe, a.fmm)
    else:
        dump(exe, a.fmm, a.char, a.png)


if __name__ == '__main__':
    main()
