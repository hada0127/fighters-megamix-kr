#!/usr/bin/env python3
"""Cold-boot the training mode of a product disc with every character that has a game list and check its move names.

usage: check_training.py --disc CUE --files DIR --out DIR [--cells 0-31] [--moves 2] [--jobs 2]
  --files  original 1ST_READ.DAT and FMM_DATA.DAT (the expected lists are built from them, tools/text/training_moves.py)
  --moves  number of moves performed from the start of the list
Per character-select cell: training mode, the inputs of the first moves, START (list window), UP to the first move
(first page), four times UP (last page). Checks: the game counted every performed move as a success, the listed moves
are the original ones, the cels in VRAM and the maps in work RAM are the built ones byte for byte, and on both pages
the four names of the window, the name next to the fighter and its condition are drawn with exactly their maps.
Characters without a game list are reported as "no list". Writes OUT/cell_NN/ (pcrun output without states) and
OUT/summary.json; exit 1 if any cell fails."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / 'pausecmd')]
import blocks  # noqa: E402
import insert  # noqa: E402
import lists  # noqa: E402
import movelist  # noqa: E402
import movetest  # noqa: E402
import pcrun  # noqa: E402
import training_moves  # noqa: E402
from blocks import CELL, vdp2  # noqa: E402

START, CONFIRM, UP, DOWN, RIGHT = 3, 0, 4, 5, 7
MENU = [[1250, 1260, START], [1500, 1510, START]] + [[1800 + 30 * i, 1810 + 30 * i, DOWN] for i in range(4)] + [
    [1920, 1930, CONFIRM], [2450, 2460, CONFIRM]]
SELECT, FIGHT, PAUSE = 2250, 3150, 100              # cursor moves, first input, frames between two moves
CHAR, CURRENT, LISTED, SECOND_LIST = 0x0609DC46, 0x0609DC50, 0x0609DC54, 0x0609FB5C
# character number of every character-select cell (as tools/pausecmd/check32.py reads them)
CELLS = (16, 17, 18, 19, 0, 1, 2, 3, 20, 21, 22, 23, 4, 5, 6, 7, 24, 25, 26, 29, 30, 8, 15, 10, 27, 28, 11, 12, 31, 9,
         14, 13)
LAYER = 2                                           # NBG with the window and the names
WINDOW = [(12, 5), (12, 8), (12, 11), (12, 14)]     # map cells of the names; next to the fighter; the condition
NAME, CONDITION = (6, 45), (3, 48)


def performed(rows):
    """Pad windows of the inputs one after the other from FIGHT, and the frame behind them."""
    presses, at = [], FIGHT
    for row in rows:
        for held, frames in movetest.frames(bytes.fromhex(row['input'])):
            presses += [[at, at + frames, b] for b in sorted(held)]
            at += frames
        at += PAUSE
    return presses, at


def scenario(cell, rows):
    """pcrun scenario; its savestates are taken after the moves, on the first page and on the last page."""
    r, c = divmod(cell, 8)
    steps = [DOWN] * r + [RIGHT] * c
    presses, at = performed(rows)
    presses += MENU + [[SELECT + 16 * i, SELECT + 16 * i + 4, b] for i, b in enumerate(steps)] + [[at, at + 10, START]]
    ups, first = len(rows), at + 80
    presses += [[first + 16 * i, first + 16 * i + 4, UP] for i in range(ups)]
    first += 16 * ups + 10
    presses += [[first + 6 + 16 * i, first + 10 + 16 * i, UP] for i in range(4)]
    last = first + 6 + 16 * 4 + 10
    return {'end': last, 'presses': presses, 'shots': {str(first): None, str(last): None},
            'states': [at - 1, first, last]}


class Screen:
    """RAM, VRAM and the pattern names of LAYER of one savestate."""

    def __init__(self, path):
        self.ram = pcrun.ram_blocks(path.read_bytes())
        state = vdp2.load_state(str(path))
        self.vram, self.cfg = state['vram'], vdp2.layer_config(state['regs'], LAYER)

    def read(self, address, n):
        return pcrun.read(self.ram, address, n)

    def characters(self, place, width):
        """VRAM character numbers of a drawn map."""
        out = []
        for i in range(width * training_moves.ROWS):
            x, y = place[0] + i % width, place[1] + i // width
            address, _, _ = vdp2.map_cell(self.cfg, self.vram, x * CELL, y * CELL)
            out.append(vdp2.pattern(self.cfg, self.vram, address)[0])
        return out


def drawn(screen, place, width, maps, move):
    """First VRAM character of the cel list when the map of a move is drawn at a place, else None."""
    size = 2 * width * training_moves.ROWS
    want = struct.unpack_from(f'>{size // 2}H', maps, size * move)
    first = {have - w for have, w in zip(screen.characters(place, width), want)}
    return first.pop() if len(first) == 1 else None


def check_page(screen, game, built, listed, top):
    """Faults of one page whose first name is entry `top` of the listed moves."""
    faults = []
    order = [listed[(top + i) % len(listed)] for i in range(4)]
    names = [(p, 'names', m) for p, m in zip(WINDOW + [NAME], order + order[:1])]
    for place, part, move in names + [(CONDITION, 'conds', order[0])]:
        cels, maps, width = built[part]
        first = drawn(screen, place, width, maps, move)
        if first is None:
            faults.append(f'{part} {move} not drawn at {place}')
        elif screen.vram[first * 32:first * 32 + len(cels)] != cels:
            faults.append(f'{part} cels in VRAM differ')
        if screen.read(movelist.LOAD + game[part]['tiles'] + len(cels), len(maps)) != maps:
            faults.append(f'{part} maps in RAM differ')
    return faults


def check_cell(a, cell, built_lists):
    char = CELLS[cell]
    if char not in built_lists:
        return {'cell': cell, 'name': movelist.FIGHTERS[char], 'ok': True, 'note': 'no list'}
    game, built = built_lists[char]
    out = a.out / f'cell_{cell:02d}'
    out.mkdir(parents=True, exist_ok=True)
    rows = insert.read_csv(os.path.join(blocks.ROOT, 'text', 'movelist', lists.slug(game['name']) + '.csv'))
    sc = scenario(cell, rows[:a.moves])
    (out / 'scenario.json').write_text(json.dumps(sc))
    with open(out / 'run.log', 'w') as log:
        subprocess.run([sys.executable, str(HERE.parent / 'pausecmd/pcrun.py'), '--disc', a.disc,
                        '--scenario', str(out / 'scenario.json'), '--out', str(out)],
                       stdout=log, stderr=log, check=True)
    after, first, last = (Screen(out / f's{n:06d}.state') for n in sc['states'])
    flags = game['flags'][-1 if after.read(SECOND_LIST, 1)[0] else 0]
    listed = [i for i, f in enumerate(flags) if f]
    faults = [] if after.read(CHAR, 1)[0] == char else [f'character {after.read(CHAR, 1)[0]}']
    if list(after.read(LISTED, len(listed))) != listed:
        faults.append('other moves listed')
    count = after.read(CURRENT, 1)[0]
    if count != a.moves:
        faults.append(f'{count} of {a.moves} moves counted')
    if not faults:
        faults = check_page(first, game, built, listed, 0) + check_page(last, game, built, listed, len(listed) - 4)
    for path in out.glob('*.state'):
        path.unlink()
    return {'cell': cell, 'name': game['name'], 'ok': not faults, 'note': f'{len(listed)} moves, {count} performed',
            'why': '; '.join(dict.fromkeys(faults))}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--disc', required=True)
    ap.add_argument('--files', required=True)
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--cells', default='0-31')
    ap.add_argument('--moves', type=int, default=2)
    ap.add_argument('--jobs', type=int, default=2)
    a = ap.parse_args()
    lo, _, hi = a.cells.partition('-')
    built_lists = {game['char']: (game, built) for game, built in training_moves.lists_of(blocks.load_files(a.files))}
    with ThreadPoolExecutor(a.jobs) as pool:
        rows = list(pool.map(lambda c: check_cell(a, c, built_lists), range(int(lo), int(hi or lo) + 1)))
    (a.out / 'summary.json').write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    for r in rows:
        print(f"cell {r['cell']:2d} {r['name']:<10} {r['note']:<24} {'OK' if r['ok'] else 'FAIL ' + r['why']}")
    print(f"{sum(r['ok'] for r in rows)}/{len(rows)} OK")
    return 0 if all(r['ok'] for r in rows) else 1


if __name__ == '__main__':
    sys.exit(main())
