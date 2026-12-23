#!/usr/bin/env python3
"""Measure the text style of original VDP2 text blocks and write a style spec (data/styles/<family>.toml).

usage:
  style_analyze.py --family F (--block STATE:LAYER:X0,Y0,X1,Y1:LABEL | --map BLOCK:OFFSET:X0,Y0,X1,Y1:LABEL) ...
                   [--files DIR --screen WxH] [--background N ...] [--height-basis cap|x]
                   [--set KEY=TOML ...] --out data/styles/F.toml

A block is a rectangle in VDP2 display coordinates (dots; end exclusive) of one NBG in a mednafen
savestate, holding one line of original text. Everything is measured on dot *indices* (0-15 of the
4bpp cel), not colours, so a spec works for every palette the screen swaps in (normal / selected).

A --map block is read from the disc files instead: map OFFSET of catalog block BLOCK (tools/text/blocks.py),
rectangle in map dots, for the --screen it is shown on. --set replaces a render value (e.g. font, body, stroke).

Measured per block (measure()):
  outline        index most often found next to an empty dot (after the shadow); thickness (x, y) = most common run of
                 outline dots between empty and fill; none when the text is one index (flat)
  shadow         an edge index whose dots (>= 90%) sit at one offset (dx, dy) in 0..3 right/down of the
                 other glyph dots, if any
  fill           remaining indices; fill_rows = most common fill index per row, top (cap height) to
                 baseline -> the per-row gradient
  cap / x height fill height of the tallest letter / most common letter height (8-connected fill parts);
                 baseline = most common bottom row of the letters, left = first text column (block coords)
  stroke (x, y)  most common horizontal fill run (stem width) / most common vertical run through bars
                 (fill runs at least 2 stems long) = bar thickness
  weight         mean stroke width of the fill (area / half perimeter), what the eye reads as boldness
  slant          dots per row of italic lean (shear that makes columns sharpest)
  spacing        most common fill-to-fill gap between neighbour letters after removing the slant;
                 word_gap = median of the gaps wider than 2 * spacing + 2
--background: indices that belong to the layer's background, not the text (e.g. the pause box dither).
"""
import argparse
import collections
import csv
import importlib.util
import math
import os
import statistics
import sys
import tomllib

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')


def load_blocks():
    spec = importlib.util.spec_from_file_location('blocks', os.path.join(ROOT, 'tools', 'text', 'blocks.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def map_dots(files, block_id, offset, rect):
    """Grid of dot indices of one map of a catalog block inside rect."""
    b = load_blocks()
    with open(os.path.join(ROOT, 'text', 'catalog.csv'), encoding='utf-8', newline='') as f:
        source = next(r['source'] for r in csv.DictReader(f) if r['block_id'] == block_id)
    x0, y0, x1, y1 = rect
    return [row[x0:x1] for row in b.Disc(b.load_files(files)).block(block_id, source).image(offset)[y0:y1]]


def load_vdp2():
    spec = importlib.util.spec_from_file_location('vdp2', os.path.join(ROOT, 'tools', 'gfx', 'vdp2.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def block_dots(state, n, rect):
    """(grid of dot indices, Counter of pattern palettes of non-zero dots) for NBG n inside rect."""
    v = load_vdp2()
    regs, vram = state['regs'], state['vram']
    cfg = v.layer_config(regs, n)
    sx, sy, zx, zy = v.scroll(regs, n)
    size = 16 if cfg['char2x2'] else 8
    x0, y0, x1, y1 = rect
    grid, pals = [], collections.Counter()
    for y in range(y0, y1):
        row = []
        for x in range(x0, x1):
            addr, dx, dy = v.map_cell(cfg, vram, int(sx + x * zx), int(sy + y * zy))
            cn, pal, hf, vf = v.pattern(cfg, vram, addr)
            d = v.char_dot(cfg, vram, cn, size - 1 - dx if hf else dx, size - 1 - dy if vf else dy)
            if d:
                pals[pal] += 1
            row.append(d)
        grid.append(row)
    return grid, pals


def mode(values, default=0):
    return collections.Counter(values).most_common(1)[0][0] if values else default


def runs(line, inside):
    """[(start, length)] of consecutive positions where inside(value) holds."""
    out, start = [], None
    for i, v in enumerate(list(line) + [None]):
        if v is not None and inside(v):
            start = i if start is None else start
        elif start is not None:
            out.append((start, i - start))
            start = None
    return out


def components(points):
    """8-connected parts of a set of (x, y)."""
    left, parts = set(points), []
    while left:
        stack, part = [left.pop()], set()
        while stack:
            x, y = stack.pop()
            part.add((x, y))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    q = (x + dx, y + dy)
                    if q in left:
                        left.remove(q)
                        stack.append(q)
        parts.append(part)
    return parts


def edge_runs(lines, outline, fill):
    """Lengths of outline runs that sit between an empty dot (or the border) and a fill dot."""
    out = []
    for line in lines:
        for s, n in runs(line, lambda v: v == outline):
            before = line[s - 1] if s > 0 else 0
            after = line[s + n] if s + n < len(line) else 0
            if (before == 0 and after in fill) or (after == 0 and before in fill):
                out.append(n)
    return out


def find_shadow(grid, cand, glyph):
    """(index, dx, dy) if index cand sits at one offset right/down of the glyph dots, else None."""
    pts = [(x, y) for y, row in enumerate(grid) for x, v in enumerate(row) if v == cand]
    best = max(((sum((x - dx, y - dy) in glyph for x, y in pts), dx, dy)
                for dx in range(4) for dy in range(4) if dx or dy))
    return (cand, best[1], best[2]) if pts and best[0] >= 0.9 * len(pts) else None


def stroke_weight(points):
    """Mean stroke width of a dot set: area / half perimeter (4-neighbour edges)."""
    edges = sum((x + dx, y + dy) not in points for x, y in points for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
    return round(2 * len(points) / edges, 2) if edges else 0.0


def best_slant(fill, baseline):
    """Shear (dots per row, 0.01 steps in -0.2..0.8) that makes the fill column histogram sharpest;
    0 unless the best shear is at least 5% sharper (upright serif text scores within noise of 0)."""
    def score(s):
        cols = collections.Counter(round(x - s * (baseline - y)) for x, y in fill)
        return sum(c * c for c in cols.values())
    best = max((score(s / 100), -abs(s), s / 100) for s in range(-20, 81))
    return best[2] if best[0] > 1.05 * score(0) else 0.0


def measure(grid, background=()):
    """Style numbers of one text block (see module doc). grid: rows of dot indices, 0 = empty."""
    grid = [[0 if v in background else v for v in row] for row in grid]
    h, w = len(grid), len(grid[0])

    def at(x, y):
        return grid[y][x] if 0 <= x < w and 0 <= y < h else 0
    edge = collections.Counter(grid[y][x] for y in range(h) for x in range(w) if grid[y][x] and any(
        at(x + dx, y + dy) == 0 for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))))
    if not edge:
        raise ValueError('block has no text dots')
    glyph = {(x, y) for y in range(h) for x in range(w) if grid[y][x]}
    shadow = None
    for cand, _ in edge.most_common():
        shadow = find_shadow(grid, cand, {p for p in glyph if at(*p) != cand})
        if shadow:
            break
    text_idx = {v for row in grid for v in row} - {0} - ({shadow[0]} if shadow else set())
    outline = next(k for k, _ in edge.most_common() if not shadow or k != shadow[0]) if len(text_idx) > 1 else None
    fill_idx = text_idx - {outline}
    fill = {p for p in glyph if at(*p) in fill_idx}
    if not fill:
        raise ValueError('block has no fill dots')

    parts = [p for p in components(fill)]
    boxes = [(min(x for x, _ in p), min(y for _, y in p), max(x for x, _ in p), max(y for _, y in p))
             for p in parts]
    cap = max(b[3] - b[1] + 1 for b in boxes)
    letters = [b for b in boxes if b[3] - b[1] + 1 > cap / 3]
    xh = mode([b[3] - b[1] + 1 for b in letters])
    baseline = mode([b[3] for b in letters])

    slant = best_slant(fill, baseline)
    spans = sorted((min(round(x - slant * (baseline - y)) for x, y in p),
                    max(round(x - slant * (baseline - y)) for x, y in p))
                   for p, b in zip(parts, boxes) if b in letters)
    gaps = [b0 - a1 - 1 for (_, a1), (b0, _) in zip(spans, spans[1:])]
    spacing = mode([g for g in gaps if g >= 0], default=1)
    words = [g for g in gaps if g > 2 * spacing + 2]

    rows = []
    for y in range(baseline - cap + 1, baseline + 1):
        rows.append(mode([at(x, y) for x in range(w) if (x, y) in fill], default=None))
    for i in range(len(rows)):            # rows without fill take the nearest row below/above
        if rows[i] is None:
            rows[i] = next((r for r in rows[i:] + rows[::-1] if r is not None))

    fill_grid = [[v if v in fill_idx else 0 for v in row] for row in grid]
    cols = [list(c) for c in zip(*grid)]
    stem = mode([n for row in fill_grid for _, n in runs(row, bool)])
    bars = [[0] * w for _ in range(h)]        # fill dots inside horizontal runs >= 2 stems = bars
    for y, row in enumerate(fill_grid):
        for s, n in runs(row, bool):
            if n >= 2 * stem:
                bars[y][s:s + n] = [1] * n
    return {
        'cap_height': cap,
        'x_height': xh,
        'baseline': baseline,
        'left': min(x for x, _ in glyph),
        'stroke': [stem, mode([n for col in zip(*bars) for _, n in runs(col, bool)], 1)],
        'weight': stroke_weight(fill),
        'slant': slant,
        'spacing': spacing,
        'word_gap': round(statistics.median(words)) if words else None,
        'fill_rows': rows,
        'outline': outline,
        'outline_size': [mode(edge_runs(grid, outline, fill_idx), 1),
                         mode(edge_runs(cols, outline, fill_idx), 1)] if outline else None,
        'shadow': shadow[0] if shadow else None,
        'shadow_offset': [shadow[1], shadow[2]] if shadow else None,
        'fill_pixels': len(fill),
    }


def toml_value(v):
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (list, tuple)):
        return '[' + ', '.join(toml_value(x) for x in v) + ']'
    if isinstance(v, str):
        return '"' + v.replace('\\', '\\\\').replace('"', '\\"') + '"'
    return repr(v)


def to_toml(family, style, blocks):
    """Spec text: top-level render values, then one [[block]] table per measured block."""
    out = [f'# Style spec "{family}" written by tools/font/style_analyze.py (measured from original blocks).',
           '# Top-level keys are what tools/font/styled.py renders with; [[block]] keeps every measurement.']
    out += [f'{k} = {toml_value(v)}' for k, v in style.items() if v is not None]
    for b in blocks:
        out += ['', '[[block]]'] + [f'{k} = {toml_value(v)}' for k, v in b.items() if v is not None]
    return '\n'.join(out) + '\n'


WEIGHT_SAMPLE = '서바이벌 모드 게임으로 돌아가기 호우스이 기술표'


def load_styled():
    spec = importlib.util.spec_from_file_location('styled', os.path.join(ROOT, 'tools', 'font', 'styled.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fit_stroke(style, weight):
    """Korean stroke (stem dots, bar lines) closest to the original mean stroke width: candidates are the
    measured stroke and up to +1 stem / +2 bar (Hangul is mostly bars where Latin is mostly stems),
    keeping the source font the measured stroke selects; a raised stem/bar must still leave one empty
    dot between skeleton lines 3 font pixels apart (ㅐ, ㅁ counters): <= floor(3 * scale) - 1.
    Ties take the thinner stroke."""
    styled = load_styled()
    sx, sy = style['stroke']
    font = styled.metrics(style)['font']
    best = None
    for cand in ([sx + i, sy + j] for i in range(2) for j in range(3)):
        trial = {**style, 'stroke': cand}
        m = styled.metrics(trial)
        if m['font'] != font or any(c > max(s, math.floor(3 * f) - 1)
                                    for c, s, f in zip(cand, (sx, sy), (m['fx'], m['fy']))):
            continue
        pixels, _ = styled.paint_style(WEIGHT_SAMPLE, trial)
        got = stroke_weight({p for p, v in pixels.items() if v in style['fill_rows'] and v != style.get('outline')})
        key = (abs(got - weight), sum(cand))
        if best is None or key < best[0]:
            best = (key, cand)
    return best[1]


def family_style(family, blocks, basis, screen, fixed=()):
    """Render spec from the block with the most fill dots (all blocks share indices, see [[block]]).
    fixed: render values chosen by hand; a fixed stroke is not fitted."""
    m = max(blocks, key=lambda b: b['fill_pixels'])
    w, h = screen
    style = {
        'family': family,
        'height': m['cap_height'] if basis == 'cap' else m['x_height'],
        'height_basis': basis,
        'xscale': 2 if w / h >= 3 else 1,        # 704x224: a dot is ~half a line wide on screen
        'stroke': m['stroke'], 'slant': m['slant'], 'spacing': m['spacing'],
        'word_gap': m['word_gap'],
        'fill_rows': m['fill_rows'][-(m['cap_height'] if basis == 'cap' else m['x_height']):],
        'outline': m['outline'], 'outline_size': m['outline_size'],
        'shadow': m['shadow'], 'shadow_offset': m['shadow_offset'],
        'palettes': [b['palette'] for b in blocks if b['palette'] is not None],
        'palette_labels': [b['label'] for b in blocks],
        'measured_stroke': m['stroke'], 'weight': m['weight'],
    }
    style.update(fixed)
    if 'stroke' not in dict(fixed):
        style['stroke'] = fit_stroke(style, m['weight'])
    return style


def parse_block(text):
    path, layer, rect, label = text.rsplit(':', 3)
    return path, int(layer), tuple(int(v) for v in rect.split(',')), label


def parse_set(text):
    return next(iter(tomllib.loads(text).items()))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--family', required=True)
    ap.add_argument('--block', action='append', default=[], type=parse_block)
    ap.add_argument('--map', action='append', default=[], type=parse_block)
    ap.add_argument('--files', default=os.path.join(os.environ.get('FMM_WORK', 'work'), 'files'))
    ap.add_argument('--screen', type=lambda t: tuple(map(int, t.split('x'))))
    ap.add_argument('--set', action='append', default=[], type=parse_set)
    ap.add_argument('--background', type=int, action='append', default=[])
    ap.add_argument('--height-basis', choices=('cap', 'x'), default='cap')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    if not a.block and not (a.map and a.screen):
        ap.error('give --block, or --map with --screen')
    v = load_vdp2()
    blocks, screen = [], a.screen
    for path, layer, rect, label in a.block:
        state = v.load_state(path)
        screen = v.screen_size(state['regs'])
        grid, pals = block_dots(state, layer, rect)
        m = measure(grid, a.background)
        blocks.append({'label': label, 'state': os.path.basename(path), 'layer': layer, 'rect': list(rect),
                       'screen': list(screen), 'palette': pals.most_common(1)[0][0], **m})
    for block_id, offset, rect, label in a.map:
        m = measure(map_dots(a.files, block_id, offset, rect), a.background)
        blocks.append({'label': label, 'map': f'{block_id}:{offset}', 'rect': list(rect), 'screen': list(screen),
                       'palette': None, **m})
    style = family_style(a.family, blocks, a.height_basis, screen, dict(a.set))
    with open(a.out, 'w') as f:
        f.write(to_toml(a.family, style, blocks))
    print(f'style_analyze: {a.family} height {style["height"]} stroke {style["stroke"]} slant {style["slant"]} '
          f'outline {style["outline"]}x{style["outline_size"]} fill {style["fill_rows"]} -> {a.out}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as e:
        sys.exit(f'style_analyze: {e}')
