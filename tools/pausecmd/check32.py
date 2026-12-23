#!/usr/bin/env python3
"""Cold-boot every character-select cell of a product disc into a 1P fight and check its pause command list.

usage: check32.py --disc CUE --files DIR --out DIR [--cells 0-31] [--jobs 2]
  --files  original 1ST_READ.DAT and FMM_DATA.DAT (the expected blocks are built from them, tools/pausecmd/lists.py)
Per cell: 1P mode, cursor DOWN r / RIGHT c from Akira, confirm, START (tried at several frames until the game
pauses), DOWN and the confirm button open the list, RIGHT once per page and once more. Checks: the open block is the fighter on
screen and equals the built one byte for byte in its LWRAM slot, the page count is the block's, RIGHT stops on the
last page, and the screens of the first and last page equal a drawing made here from the block, dot for dot.
Writes OUT/cell_NN/ (pcrun output) and OUT/summary.json; exit 1 if any cell fails."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import struct
import subprocess
import sys

from PIL import Image, ImageChops

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lists  # noqa: E402
import mkwrites  # noqa: E402

MENU = [[1250, 1262, 3], [1500, 1512, 3], [2431, 2441, 0], [3032, 3042, 0], [3302, 3312, 0], [3602, 3612, 0]]
STARTS = (4303, 4250, 4400, 4200, 4500, 4600, 4150, 4700)
SLOT, CHARS, PAUSER, SEL = 0x00224000, 0x060E103C, 0x060E1007, 0x0609FB5C
FIRST, STEP = 110, 16                               # frames after START: first page shot, one page per STEP
SCREEN = (0, 16, 704, 464)                          # the 704x448 display area in a 704x480 shot


def scenario(cell, t, turns, vars_addr):
    """turns = number of RIGHT presses."""
    r, c = divmod(cell, 8)
    nav = [[2750 + 16 * i, 2754 + 16 * i, 5] for i in range(r)]
    nav += [[2750 + 16 * (r + i), 2754 + 16 * (r + i), 7] for i in range(c)]
    pages = [[t + FIRST + 2 + STEP * i, t + FIRST + 6 + STEP * i, 7] for i in range(turns)]
    end = t + FIRST + STEP * turns + 2
    return {'end': end, 'presses': MENU + nav + [[t, t + 12, 3], [t + 40, t + 44, 5], [t + 60, t + 64, 0]] + pages,
            'shots': {str(t + FIRST): None, str(end): None},
            'peek': {str(end): [[vars_addr, 16], [CHARS, 2], [PAUSER, 1], [SEL, 1], [SLOT, 0x4000]]}}


def draw(block, sel, page):
    """704x448 image of one page, drawn from the block as pausecmd.src documents it."""
    head = struct.unpack_from('>8H', block)
    two_plane, pool = head[1], head[3]
    table = head[5 + 2 * sel] + 26 * page
    colours = [struct.unpack_from('>4H', block, 16 + 8 * p) for p in range(8)]
    rgb = [[tuple((v >> s & 31) * 255 // 31 for s in (0, 5, 10)) for v in p] for p in colours]
    img = Image.new('RGB', (704, 448), rgb[0][0])
    px = img.load()

    def cell(name, col, row):
        n, pal = (name & 0xFFF) - lists.CHAR0, rgb[(name >> 12) - 5]
        planes = [pool + 16 * n, pool + 16 * n + 8] if n < two_plane else [pool + 8 * (n + two_plane)]
        for y in range(8):
            for x in range(8):
                v = sum((block[p + y] >> 7 - x & 1) << i for i, p in enumerate(planes))
                px[col * 8 + x, row * 8 + y] = pal[v]
    for line in range(lists.LINES):
        at = struct.unpack_from('>H', block, table + 2 * line)[0]
        blank = struct.unpack_from('>H', block, at)[0]
        col = 0
        while col < lists.COLS:
            at += 2
            code = struct.unpack_from('>H', block, at)[0]
            if code < 0x1000:
                names = [(blank + 1, blank, blank, blank)] * code
            elif code < 0x8000:
                names = [(blank + 1, code + 2 * i, code + 2 * i + 1, blank) for i in range(2)]
            else:
                names = [tuple(code + 4 * i + k for k in range(4)) for i in range(3)]
            for column in names:
                for k, name in enumerate(column):
                    cell(name, col, 2 + 4 * line + k)
                col += 1
    return img


def same(shot, image):
    """True when no channel differs by more than one 5-bit step (the core expands 5 to 8 bits its own way)."""
    diff = ImageChops.difference(Image.open(shot).convert('RGB').crop(SCREEN), image)
    return max(hi for _, hi in diff.getextrema()) <= 8


def judge(run_dir, blocks, t):
    res = json.loads((run_dir / 'result.json').read_text())
    if res['error'] or not res['peeks']:
        return {'ok': False, 'why': res['error'] or 'no peek'}
    [peek] = res['peeks'].values()
    values = {int(k, 16): bytes.fromhex(v) for k, v in peek.items()}
    [state] = [v for k, v in values.items() if k not in (CHARS, PAUSER, SEL, SLOT)]
    char, sel = values[CHARS][0], int(values[SEL][0] != 0)
    ptr, opened, page, pages = struct.unpack_from('>IBBB', state)
    block = blocks[char]
    want = struct.unpack_from('>H', block, 8 + 4 * sel)[0]
    first, last = (run_dir / s['file'] for s in res['shots'])
    checks = {'list not open': opened == 1 and ptr == SLOT, 'block in RAM differs': values[SLOT][:len(block)] == block,
              f'{pages} pages, not {want}': pages == want, f'stopped on page {page + 1}': page == want - 1}
    if all(checks.values()):
        checks['first page drawn wrong'] = same(first, draw(block, sel, 0))
        checks['last page drawn wrong'] = same(last, draw(block, sel, want - 1))
    why = [k for k, ok in checks.items() if not ok]
    return {'char': char, 'name': lists.movelist.FIGHTERS[char], 'sel': sel, 'pages': pages, 'bytes': len(block),
            'paused_by': values[PAUSER][0], 'ok': not why, 'why': '; '.join(why)}


def run_cell(a, cell, blocks, vars_addr):
    d = a.out / f'cell_{cell:02d}'
    d.mkdir(parents=True, exist_ok=True)
    turns = max(struct.unpack_from('>H', b, 8)[0] for b in blocks)
    for t in STARTS:
        (d / 'scenario.json').write_text(json.dumps(scenario(cell, t, turns, vars_addr)))
        with open(d / 'run.log', 'w') as log:
            subprocess.run(['nice', '-n', '15', sys.executable, str(HERE / 'pcrun.py'), '--disc', a.disc, '--scenario',
                            str(d / 'scenario.json'), '--out', str(d)], stdout=log, stderr=subprocess.STDOUT)
        r = dict(judge(d, blocks, t), cell=cell, start=t)
        if r.get('paused_by') == 1:
            break
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--disc', required=True)
    ap.add_argument('--files', required=True, type=Path)
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--cells', default='0-31')
    ap.add_argument('--jobs', type=int, default=2)
    a = ap.parse_args()
    lo, _, hi = a.cells.partition('-')
    exe, archive = ((a.files / n).read_bytes() for n in (mkwrites.EXE, mkwrites.ARCHIVE))
    blocks = lists.blocks(exe, archive)
    vars_addr = mkwrites.code(bytes(4 * len(blocks)), bytes(4))[2]['vars']
    with ThreadPoolExecutor(a.jobs) as pool:
        rows = list(pool.map(lambda c: run_cell(a, c, blocks, vars_addr), range(int(lo), int(hi or lo) + 1)))
    (a.out / 'summary.json').write_text(json.dumps(rows, indent=1))
    for r in rows:
        print(f"cell {r['cell']:2d} {r.get('name', '-'):<10} pages {r.get('pages', '-')} bytes {r.get('bytes', '-')} "
              f"start {r['start']} {'OK' if r['ok'] else 'FAIL ' + r['why']}")
    print(f"{sum(r['ok'] for r in rows)}/{len(rows)} OK")
    sys.exit(0 if all(r['ok'] for r in rows) else 1)


if __name__ == '__main__':
    main()
