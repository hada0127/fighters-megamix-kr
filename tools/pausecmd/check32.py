#!/usr/bin/env python3
"""Cold-boot every character-select cell of a product disc into a 1P fight and check its pause move list.

usage: check32.py --disc CUE --exe 1ST_READ.DAT --fmm DIR --labels LABELS --out DIR [--cells 0-31] [--jobs 2]
  --exe/--fmm  source exe and extracted chunks (expected lists, tools/pausecmd/movelist.py)
  --labels     sh2enc label file of the built cave (address of 'vars')
Per cell: 1P mode, cursor DOWN r / RIGHT c from Akira, confirm, START (tried at several frames until the
game pauses), A opens the list, shot of the first page, RIGHT x14 (shots at top 8 and 48, where the widest
names of MAHLER/B.M. and JACKY are), shot of the last page, one more DOWN, shot (must equal the
last page above the blinking label), RAM read. Checks: the open record is the fighter on screen, its pointers
are that character's list in its slot, listed count = the dump's count, top = max(count - 8, 0).
Writes OUT/cell_NN/ (pcrun output) and OUT/summary.json; exit 1 if any cell fails."""
import argparse
import json
import os
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import movelist  # noqa: E402

MENU = [[1250, 1262, 3], [1500, 1512, 3], [2431, 2441, 0], [3032, 3042, 0], [3302, 3312, 0], [3602, 3612, 0]]
STARTS = (4303, 4250, 4400, 4200, 4500, 4600, 4150, 4700)
SLOTS = (0x00224000, 0x00234800)
CHARS, PAUSER, SEL = 0x060E103C, 0x060E1007, 0x0609FB5C


def scenario(cell, t, vars_addr):
    r, c = divmod(cell, 8)
    nav = [[2750 + 16 * i, 2754 + 16 * i, 5] for i in range(r)]
    nav += [[2750 + 16 * (r + i), 2754 + 16 * (r + i), 7] for i in range(c)]
    pages = [[t + 120 + 20 * i, t + 124 + 20 * i, 7] for i in range(14)]
    presses = MENU + nav + [[t, t + 12, 3], [t + 60, t + 64, 8]] + pages
    presses += [[t + 430, t + 434, 5], [t + 480, t + 484, 8], [t + 560, t + 570, 3]]
    shots = {str(t + k): None for k in (40, 100, 150, 235, 420, 470, 520, 640)}
    peek = {str(t + 470): [[vars_addr, 44], [CHARS, 2], [PAUSER, 1], [SEL, 1]]}
    return {'end': t + 640, 'presses': presses, 'shots': shots, 'peek': peek}


def expected(exe, fmm, ch, sel):
    """(listed count, flags/maps/tiles chunk offsets) of character ch, or (0, None) without game data."""
    m = movelist.character(exe, fmm, ch)
    if m['chunk'] is None:
        return 0, None
    fl = movelist.u32(exe, movelist.FLAGS + 8 * ch + (4 if sel else 0)) - movelist.LOAD
    return sum(1 for f in movelist.flag_list(m['data'], fl + movelist.LOAD) if f), \
        (fl, m['names']['maps'], m['names']['tiles'])


def same_list(a, b):
    """True if two shots are equal above the blinking 'nP PAUSE' label (y >= 400)."""
    from PIL import Image
    if not (a and b):
        return False
    a, b = (Image.open(f).convert('RGB').crop((0, 0, 704, 400)).tobytes() for f in (a, b))
    return a == b


def judge(run_dir, exe, fmm, t):
    res = json.load(open(os.path.join(run_dir, 'result.json')))
    pk = res['peeks'].get(str(t + 470))
    if res['error'] or not pk:
        return {'ok': False, 'why': res['error'] or 'no peek'}
    v = bytes.fromhex(next(h for a, h in pk.items() if a not in (f'{CHARS:08x}', f'{PAUSER:08x}', f'{SEL:08x}')))
    p1, p2 = bytes.fromhex(pk[f'{CHARS:08x}'])
    rec_ptr, open_, top, cnt = struct.unpack_from('>IBBB', v, 0)
    rec = struct.unpack_from('>4I', v, 12)
    sel = int(pk[f'{SEL:08x}'], 16)
    n_exp, offs = expected(exe, fmm, p1, sel)
    shots = {s['frame'] - t: s['sha256'] for s in res['shots']}
    files = {s['frame'] - t: os.path.join(run_dir, s['file']) for s in res['shots']}
    out = {'char': p1, 'name': movelist.FIGHTERS[p1], 'p2': p2, 'paused_by': int(pk[f'{PAUSER:08x}'], 16),
           'open': open_, 'top': top, 'listed': cnt, 'expected': n_exp, 'sel': sel,
           'last_eq_extra': same_list(files.get(420), files.get(470)), 'first': shots.get(100), 'last': shots.get(420)}
    why = []
    if out['paused_by'] != 1 or not open_:
        why.append('list not open')
    if rec[0] != p1:
        why.append(f'record char {rec[0]} != fighter {p1}')
    if offs and tuple(x - SLOTS[0] for x in rec[1:]) != offs:
        why.append('record pointers differ from the dump')
    if cnt != n_exp:
        why.append(f'listed {cnt} != dump {n_exp}')
    if top != max(cnt - 8, 0):
        why.append(f'top {top} != {max(cnt - 8, 0)}')
    if not out['last_eq_extra']:
        why.append('extra DOWN changed the last page')
    out.update(ok=not why, why='; '.join(why))
    return out


def run_cell(a, cell, exe, vars_addr):
    for t in STARTS:
        d = os.path.join(a.out, f'cell_{cell:02d}')
        os.makedirs(d, exist_ok=True)
        sc = os.path.join(d, 'scenario.json')
        with open(sc, 'w') as f:
            json.dump(scenario(cell, t, vars_addr), f)
        with open(os.path.join(d, 'run.log'), 'w') as log:
            subprocess.run(['nice', '-n', '15', sys.executable, os.path.join(HERE, 'pcrun.py'), '--disc', a.disc,
                            '--scenario', sc, '--out', d], stdout=log, stderr=subprocess.STDOUT)
        r = judge(d, exe, a.fmm, t)
        r.update(cell=cell, start=t)
        if r.get('paused_by') == 1:
            return r
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for k in ('--disc', '--exe', '--fmm', '--labels', '--out'):
        ap.add_argument(k, required=True)
    ap.add_argument('--cells', default='0-31')
    ap.add_argument('--jobs', type=int, default=2)
    a = ap.parse_args()
    lo, _, hi = a.cells.partition('-')
    cells = range(int(lo), int(hi or lo) + 1)
    exe = open(a.exe, 'rb').read()
    vars_addr = next(int(v, 16) for k, v in (l.split() for l in open(a.labels)) if k == 'vars')
    with ThreadPoolExecutor(a.jobs) as ex:
        rows = list(ex.map(lambda c: run_cell(a, c, exe, vars_addr), cells))
    with open(os.path.join(a.out, 'summary.json'), 'w') as f:
        json.dump(rows, f, indent=1)
    for r in rows:
        print(f"cell {r['cell']:2d} char {r.get('char', '-'):>2} {r.get('name', '-'):<10} listed {r.get('listed', '-')}"
              f"/{r.get('expected', '-')} top {r.get('top', '-')} start {r['start']} {'OK' if r['ok'] else 'FAIL ' + r['why']}")
    sys.exit(0 if all(r['ok'] for r in rows) else 1)


if __name__ == '__main__':
    main()
