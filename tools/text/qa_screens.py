#!/usr/bin/env python3
"""Compare menu screens of a Korean build with a control build (same components without korean), cold boot.

usage: qa_screens.py --scenario JSON [...] --korean CUE --control CUE --out DIR [--files DIR] [--drift N]

Both discs run the scenario with tools/run/runner.py. For every shot frame:
  - in the savestates, every inserted map (tools/text/insert.py) is searched in the 4bpp layers by its cel contents:
    the old map in the control, the new map in the Korean build; so are the letters of an extended glyph font;
  - the dots that differ outside the screen area of those maps must be 0. The Korean build may load a few frames
    earlier or later, so the best control frame within +-N (default 12) counts;
  - a menu whose main loop always ends too late loses button presses; it must not when the control's loop is in time.
Prints one line per shot and writes OUT/report.json. Exit 1 when a shot has dots that differ outside the maps, an old
map of the control has no new map in the Korean build ("missing"), or a loop that is always late."""
import argparse
import json
import os
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blocks  # noqa: E402
import insert  # noqa: E402
import training_moves  # noqa: E402
from blocks import CELL, ROOT, vdp2  # noqa: E402

LOOPS = 0x6E7B8         # work RAM high: word that counts the passes of the main loop that ended before the next frame
LETTER_CELS = 2         # different cels of a font on screen that count as its letters (one alone can be a frame line)


def cell_maps(cels, maps):
    """{map offset: [[cel bytes per column] per row]}."""
    out = {}
    for offset, raw in maps.items():
        w, h = raw[1], raw[3]
        cells = [(int.from_bytes(raw[4 + 2 * i:6 + 2 * i], 'big') & 0xFFF) * 32 for i in range(w * h)]
        out[offset] = [[bytes(cels[c:c + 32]) for c in cells[y * w:y * w + w]] for y in range(h)]
    return out


def added_text(old, new):
    """(old, new) cells of a map; when the old one is one repeated cel, no old cells and the part with the new text, or that
    cel (each place counts, other maps lie on top) when the new one repeats it too."""
    if len({c for row in old for c in row}) > 1:
        return old, new
    if {c for row in new for c in row} == {old[0][0]}:
        return [[old[0][0]]], [[old[0][0]]]
    changed = [(x, y) for y, row in enumerate(new) for x, c in enumerate(row) if c != old[0][0]]
    (x0, x1), (y0, y1) = ((min(v), max(v) + 1) for v in zip(*changed))
    return [], [row[x0:x1] for row in new[y0:y1]]


def inserted_maps(files):
    """[(name, old cells, new cells)] of every map the component changes; of a glyph table only the changed rows."""
    out = []
    for block, images in insert.changed_blocks(blocks.Disc(files), insert.load_screens()):
        cels, maps = insert.to_cells(block, images)

        def headed(offset, raw):
            width = block.widths.get(offset)
            return struct.pack('>2H', width, len(raw) // 2 // width) + raw if width else raw
        old = cell_maps(block.cels.raw, {o: headed(o, s.raw) for o, s in block.maps.items()})
        new = cell_maps(cels, {o: headed(o, raw) for o, raw in maps.items()})
        for o, (_, changed) in images.items():
            if changed and o in block.widths:
                rows = [y for y, row in enumerate(new[o]) if row != old[o][y]]
                out.append((f'{block.id}/{o}', [old[o][y] for y in rows], [new[o][y] for y in rows]))
            elif changed:
                out.append((f'{block.id}/{o}', *added_text(old[o], new[o])))
    return out


def split_maps(cels, maps, header):
    """{number: [[cel content]]} of maps that lie one after the other without the size header."""
    size = 2 * header[1] * header[3]
    return cell_maps(cels, {n: header + maps[n * size:(n + 1) * size] for n in range(len(maps) // size)})


def training_maps(files):
    """[(name, old cells, new cells)] of the move names and conditions of the training mode."""
    out = []
    for game, built in training_moves.lists_of(files):
        for part, (cels, maps, width) in built.items():
            old, header = game[part], struct.pack('>2H', width, training_moves.ROWS)
            before = split_maps(game['data'][old['tiles']:], game['data'][old['maps']:][:len(maps)], header)
            after = split_maps(cels, maps, header)
            out += [(f"{game['name']} {part} {n}", before[n], after[n]) for n in before]
    return out


def letters(cels):
    """Cel contents of a font, one-colour cels left out."""
    return {cel for cel in (bytes(cels[i:i + 32]) for i in range(0, len(cels) - 31, 32)) if len(set(cel)) > 1}


def glyph_cells(files):
    """[(name, old cel contents, new cel contents)] of the fonts of letter-by-letter text. The letters of an English font
    that a Korean one replaces ([insert.share]) count as old letters of that one."""
    out = []
    disc, screens = blocks.Disc(files), insert.load_screens()
    replaced = {}
    for english, font, _ in insert.shares(disc, screens):
        replaced.setdefault(font.id, set()).update(letters(english.cels.raw))
    for block, cels, *_ in insert.extended_fonts(disc, screens) + insert.redrawn_fonts(disc, screens):
        old = letters(block.cels.raw)
        out.append((block.id + '/letters', old | replaced.get(block.id, set()), letters(cels) - old))
    return out


def layer_cells(state, n, dx):
    """(cels as [row][column] over the visible scroll area, function from a cell position to a screen rect)."""
    regs, vram = state['regs'], state['vram']
    cfg = vdp2.layer_config(regs, n)
    if cfg['bpp'] != 4 or cfg['char2x2']:
        return None
    w, h = vdp2.screen_size(regs)
    sx, sy, zx, zy = vdp2.scroll(regs, n)
    x0, y0 = int(sx) // CELL - 1, int(sy) // CELL - 1
    grid = []
    for cy in range(int(h * zy) // CELL + 3):
        row = []
        for cx in range(int(w * zx) // CELL + 3):
            address, _, _ = vdp2.map_cell(cfg, vram, (x0 + cx) * CELL, (y0 + cy) * CELL)
            at = vdp2.pattern(cfg, vram, address)[0] * 32 & vdp2.VRAM_MASK
            row.append(vram[at:at + 32])
        grid.append(row)

    def rect(cx, cy, cells_w, cells_h):
        left, top = ((x0 + cx) * CELL - sx) / zx + (dx if zx == 1 else 0), ((y0 + cy) * CELL - sy) / zy
        return [int(left), int(top), int(left + cells_w * CELL / zx) + 1, int(top + cells_h * CELL / zy) + 1]
    return grid, rect


def find(grid, cells):
    """[(column, row)] where at least 9 of 10 non-blank cels of a map are on the layer."""
    blank = bytes(32)
    want = [(x, y, c) for y, row in enumerate(cells) for x, c in enumerate(row) if c != blank]
    if not want:
        return []
    ax, ay, anchor = want[len(want) // 2]
    out = []
    for gy, row in enumerate(grid):
        for gx, c in enumerate(row):
            if c != anchor:
                continue
            ox, oy = gx - ax, gy - ay
            hits = sum(0 <= oy + y < len(grid) and 0 <= ox + x < len(row) and grid[oy + y][ox + x] == cel
                       for x, y, cel in want)
            if hits >= 0.9 * len(want):
                out.append((ox, oy))
    return out


def located(state, maps, fonts, which, dx=0):
    """{map or font name: [screen rects]} of the maps and letters (1 = old, 2 = new cells) on every 4bpp layer."""
    out = {}
    for n in vdp2.enabled_layers(state['regs']):
        layer = layer_cells(state, n, dx)
        if layer:
            grid, rect = layer
            shown = {c for row in grid for c in row}
            for m in maps:
                cells = m[which]
                if not any(c in shown and any(c) for row in cells for c in row):
                    continue
                out.setdefault(m[0], []).extend(rect(x, y, len(cells[0]), len(cells)) for x, y in find(grid, cells))
            for f in fonts:
                cels = {c for row in grid for c in row if c in f[which]}
                if len(cels) >= LETTER_CELS:
                    out.setdefault(f[0], []).extend(rect(x, y, 1, 1) for y, row in enumerate(grid)
                                                    for x, c in enumerate(row) if c in cels)
    return {k: v for k, v in out.items() if v}


def missing(old, new):
    """Old maps without a new map, but not a match inside another old map (a word that a larger map repeats) or at the
    place of a replaced one (two screens with the same word)."""
    def inside(a, b):
        return a[0] >= b[0] and a[1] >= b[1] and a[2] <= b[2] and a[3] <= b[3]
    every = [(r, name in new) for name, rects in old.items() for r in rects]
    return sorted(name for name, rects in old.items() if name not in new
                  and not all(any(inside(r, other) and (r != other or replaced) for other, replaced in every)
                              for r in rects))


def outside(a, b, boxes):
    """Dots that differ between two pictures outside the boxes (picture coordinates)."""
    from PIL import ImageChops, ImageDraw
    diff = ImageChops.difference(a, b).convert('L').point(lambda v: 255 if v else 0)
    draw = ImageDraw.Draw(diff)
    for x0, y0, x1, y1 in boxes:
        draw.rectangle([x0, y0, x1 - 1, y1 - 1], fill=0)
    return diff.histogram()[255], diff.getbbox()


def shifted(scenario):
    """Presses for the control: those from frame control[0] on come control[1] frames later. A fight starts some frames
    apart in the two builds (other load times), and a paused fight must stop at the same moment."""
    start, frames = scenario.get('control', (0, 0))
    return [[a + frames, b + frames, k] if a >= start else [a, b, k] for a, b, k in scenario['presses']]


def run(disc, scenario, out):
    cmd = [sys.executable, os.path.join(ROOT, 'tools', 'run', 'runner.py'), '--disc', disc, '--scenario', scenario, '--out', out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise ValueError(r.stderr.strip().splitlines()[-1])


def loop_count(path):
    """Passes of the game's main loop that ended in time so far, from a savestate (work RAM is stored as little endian words)."""
    with open(path, 'rb') as f:
        data = f.read()
    name = b'WorkRAMH'
    high, low = struct.unpack_from('<2H', data, data.index(name) + len(name) + 4 + LOOPS)
    return high << 16 | low


def picture(folder, frame):
    from PIL import Image
    name = next(f for f in sorted(os.listdir(folder)) if f.startswith(f'f{frame:06d}_'))
    return Image.open(os.path.join(folder, name)).convert('RGB')


def compare(scenario, korean, control, out, maps, fonts, drift):
    """Run both discs; [{frame, maps, missing, outside, drift, bbox, loops}] per shot; loops = passes of
    the main loop in time since the shot before, [Korean, control]."""
    with open(scenario) as f:
        sc = json.load(f)
    frames = sorted(map(int, sc['shots']))
    os.makedirs(out, exist_ok=True)
    rows, near = [], range(-drift, drift + 1)
    for name, disc, shots in (('kor', korean, frames), ('ctl', control, [n + d for n in frames for d in near])):
        path = os.path.join(out, name + '.json')
        with open(path, 'w') as f:       # a state holds the VDP2 data of the next frame (docs/qa/P2.md)
            presses = shifted(sc) if name == 'ctl' else sc['presses']
            json.dump({**sc, 'presses': presses, 'end': max(shots) + 1, 'shots': {str(n): None for n in shots},
                       'states': [n - 1 for n in frames]}, f)
        run(disc, path, os.path.join(out, name))
    last = {}
    for n in frames:
        passed = {k: loop_count(os.path.join(out, k, f's{n - 1:06d}.state')) for k in ('kor', 'ctl')}
        states = {k: vdp2.load_state(os.path.join(out, k, f's{n - 1:06d}.state')) for k in ('kor', 'ctl')}
        shot = picture(os.path.join(out, 'kor'), n)
        top = (shot.height - vdp2.screen_size(states['kor']['regs'])[1]) // 2       # the picture has a border above
        tries = {}
        for dx in (0, 8):         # the core shows an unzoomed layer 8 dots further right on some screens (menus, not fights)
            old, new = located(states['ctl'], maps, fonts, 1, dx), located(states['kor'], maps, fonts, 2, dx)
            kept = located(states['kor'], [], fonts, 1, dx)                         # old letters (digits) in Korean strings
            boxes = [(x0, y0 + top, x1, y1 + top) for v in (old, new, kept) for rects in v.values()
                     for x0, y0, x1, y1 in rects]
            tries.update({(d, dx): outside(shot, picture(os.path.join(out, 'ctl'), n + d), boxes) for d in near})
        best = min(tries, key=lambda k: (tries[k][0], abs(k[0]), k[1]))
        old = {name: [r for r in rects if r not in kept.get(name, [])] for name, rects in old.items()}
        rows.append({'frame': n, 'maps': sorted(new), 'missing': missing(old, new),
                     'outside': tries[best][0], 'bbox': tries[best][1], 'drift': best[0],
                     'loops': [passed[k] - last.get(k, passed[k]) for k in passed]})
        last = passed
    shown = {name for r in rows for name in r['maps']}      # blinking text: off in one build, on a frame earlier in the other
    for r in rows:
        r['missing'] = [name for name in r['missing'] if name not in shown]
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--scenario', nargs='+', required=True)
    ap.add_argument('--korean', required=True)
    ap.add_argument('--control', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--files', default=os.path.join(os.environ.get('FMM_WORK', 'work'), 'files'))
    ap.add_argument('--drift', type=int, default=12)
    a = ap.parse_args()
    files, bad = blocks.load_files(a.files), 0
    maps, fonts = inserted_maps(files) + training_maps(files), glyph_cells(files)
    for scenario in a.scenario:
        name = os.path.splitext(os.path.basename(scenario))[0]
        rows = compare(scenario, a.korean, a.control, os.path.join(a.out, name), maps, fonts, a.drift)
        with open(os.path.join(a.out, name, 'report.json'), 'w') as f:
            json.dump(rows, f, indent=1)
        for r in rows:
            fail = r['outside'] or r['missing'] or r['loops'][0] == 0 < r['loops'][1]
            bad += bool(fail)
            print(f"{'FAIL' if fail else 'ok  '} {name} f{r['frame']}: {len(r['maps'])} maps, missing {r['missing']}, "
                  f"outside {r['outside']} {r['bbox'] or ''} (control frame {r['drift']:+d}, loops in time {r['loops']})")
    return 1 if bad else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, StopIteration) as e:
        sys.exit(f'qa_screens: {e}')
