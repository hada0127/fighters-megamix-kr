#!/usr/bin/env python3
"""Text -> VDP2 4bpp cels + cell map, drawn with the Galmuri bitmap fonts in font/ (OFL-1.1).

usage:
  render.py --profile P --text T --fg N [--outline N] [--shadow N] --out BASE
  render.py --style data/styles/F.toml --text T --out BASE     original-style text (tools/font/styled.py)

writes BASE.cel (deduplicated 4bpp cels, tools/gfx/vdp2.py layout) and BASE.json
({profile, cells_w, cells_h, tiles, map}: map rows hold cel indices into BASE.cel).
Dot value 0 is transparent; --fg/--outline/--shadow are the palette indices (1-15) of the target screen.
Outline = the 8 neighbours of the glyph dots; shadow = glyph (+ outline) moved 1 font pixel right and down.
Exits 1 on a character the profile's font does not have (never substitutes), on text wider than the
profile allows, or on a dot outside the band.

Profiles (docs/qa/P2.md minimum legible Hangul, docs/qa/P3.md name strips):
  menu_hi   704x480 menus: Galmuri14 (Hangul up to 15x14), band 3 cell rows (24 lines)
  menu_lo   704x240 menus: Galmuri11-Bold with every font pixel 2 dots wide (Hangul up to 22x11
            dots x lines, square on screen), band 2 cell rows (16 lines)
  movename  move-list name strip: as menu_hi, at most 44 cells wide
"""
import argparse
import importlib.util
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
CELL = 8

# baseline = band line of the font's y=0 row (Galmuri ink spans y -3..13 in Galmuri14, -2..10 in
# Galmuri11-Bold; one line of outline above, outline + shadow below).
PROFILES = {
    'menu_hi': {'font': 'Galmuri14.bdf', 'xscale': 1, 'rows': 3, 'baseline': 16, 'max_cells': 88},
    'menu_lo': {'font': 'Galmuri11-Bold.bdf', 'xscale': 2, 'rows': 2, 'baseline': 11, 'max_cells': 88},
    'movename': {'font': 'Galmuri14.bdf', 'xscale': 1, 'rows': 3, 'baseline': 16, 'max_cells': 44},
}


class RenderError(Exception):
    pass


def load_vdp2():
    spec = importlib.util.spec_from_file_location('vdp2', os.path.join(ROOT, 'tools', 'gfx', 'vdp2.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_bdf(path):
    """{codepoint: (dwidth, w, h, xoff, yoff, [row bits as int, MSB = left])} from a BDF file."""
    glyphs, cur, rows = {}, None, None
    with open(path, encoding='utf-8') as f:
        for line in f:
            key, _, rest = line.strip().partition(' ')
            if key == 'ENCODING':
                cur = int(rest)
            elif key == 'DWIDTH':
                dwidth = int(rest.split()[0])
            elif key == 'BBX':
                w, h, xoff, yoff = map(int, rest.split())
            elif key == 'BITMAP':
                rows = []
            elif key == 'ENDCHAR':
                nbits = len(rows[0]) * 4 if rows else 0
                glyphs[cur] = (dwidth, w, h, xoff, yoff, [int(r, 16) >> (nbits - w) for r in rows])
                rows = None
            elif rows is not None:
                rows.append(key)
    return glyphs


def glyph_dots(text, glyphs, font_name, baseline):
    """Set of (x, y) font pixels of the text, pen starting at x = 2."""
    dots, pen = set(), 2
    for ch in text:
        if ord(ch) not in glyphs:
            raise RenderError(f'character U+{ord(ch):04X} {ch!r} not in {font_name}')
        dwidth, w, h, xoff, yoff, rows = glyphs[ord(ch)]
        for r, bits in enumerate(rows):
            for c in range(w):
                if bits >> (w - 1 - c) & 1:
                    dots.add((pen + xoff + c, baseline - (yoff + h - 1 - r)))
        pen += dwidth
    return dots


def paint(dots, fg, outline, shadow):
    """{(x, y): palette index}: shadow under outline under glyph."""
    body = set(dots)
    if outline is not None:
        body |= {(x + dx, y + dy) for x, y in dots for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    out = {}
    if shadow is not None:
        out.update({(x + 1, y + 1): shadow for x, y in body})
    if outline is not None:
        out.update({p: outline for p in body})
    out.update({p: fg for p in dots})
    return out


def to_cells(pixels, profile):
    """(cels, map) from painted font pixels: x scaled, padded to whole cells, identical cels merged."""
    height = profile['rows'] * CELL
    xs = profile['xscale']
    if any(x < 0 or not 0 <= y < height for x, y in pixels):
        raise RenderError(f'text does not fit the {height}-line band')
    cells_w = -(-(max(x for x, _ in pixels) + 1) * xs // CELL) if pixels else 1
    if cells_w > profile['max_cells']:
        raise RenderError(f'text is {cells_w} cells wide, limit {profile["max_cells"]}')
    grid = [[0] * (cells_w * CELL) for _ in range(height)]
    for (x, y), v in pixels.items():
        for i in range(xs):
            grid[y][x * xs + i] = v
    cels, index, cmap = [], {}, []
    for cy in range(profile['rows']):
        row = []
        for cx in range(cells_w):
            cel = tuple(grid[cy * CELL + y][cx * CELL + x] for y in range(CELL) for x in range(CELL))
            if cel not in index:
                index[cel] = len(cels)
                cels.append(list(cel))
            row.append(index[cel])
        cmap.append(row)
    return cels, cmap


_fonts = {}


def render(text, profile_name, fg, outline=None, shadow=None):
    """(cels, map) for one line of text; raises RenderError."""
    for v in (fg, outline, shadow):
        if v is not None and not 1 <= v <= 15:
            raise RenderError(f'palette index {v} not in 1..15')
    profile = PROFILES[profile_name]
    if profile['font'] not in _fonts:
        _fonts[profile['font']] = load_bdf(os.path.join(ROOT, 'font', profile['font']))
    dots = glyph_dots(text, _fonts[profile['font']], profile['font'], profile['baseline'])
    return to_cells(paint(dots, fg, outline, shadow), profile)


def render_with_style(text, path):
    """(cels, map, {family, baseline}) via tools/font/styled.py (loaded here: it imports this module)."""
    spec = importlib.util.spec_from_file_location('styled', os.path.join(ROOT, 'tools', 'font', 'styled.py'))
    styled = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(styled)
    style = styled.load_style(path)
    try:
        cels, cmap, info = styled.render_style(text, style)
    except styled.RenderError as e:
        raise RenderError(str(e))
    return cels, cmap, {'family': style['family'], 'baseline': info['baseline']}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--profile', choices=sorted(PROFILES))
    ap.add_argument('--style', help='style spec (data/styles/<family>.toml); palette indices come from it')
    ap.add_argument('--text', required=True)
    ap.add_argument('--fg', type=int)
    ap.add_argument('--outline', type=int)
    ap.add_argument('--shadow', type=int)
    ap.add_argument('--out', required=True, help='output path without extension')
    a = ap.parse_args()
    if bool(a.profile) == bool(a.style) or (a.profile and a.fg is None):
        ap.error('give --profile with --fg, or --style')
    try:
        if a.style:
            cels, cmap, meta = render_with_style(a.text, a.style)
        else:
            (cels, cmap), meta = render(a.text, a.profile, a.fg, a.outline, a.shadow), {'profile': a.profile}
    except RenderError as e:
        sys.exit(f'render: {e}')
    with open(a.out + '.cel', 'wb') as f:
        f.write(load_vdp2().encode_cells(cels, 4))
    with open(a.out + '.json', 'w') as f:
        json.dump({**meta, 'cells_w': len(cmap[0]), 'cells_h': len(cmap), 'tiles': len(cels), 'map': cmap}, f)
    print(f'render: {meta.get("profile") or meta["family"]} {len(cmap[0])}x{len(cmap)} cells, {len(cels)} tiles')


if __name__ == '__main__':
    main()
