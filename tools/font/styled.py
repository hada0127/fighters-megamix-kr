#!/usr/bin/env python3
"""Draw text in a measured original style (data/styles/<family>.toml, see style_analyze.py).

Pipeline per glyph (all in screen dots x / lines y, y measured up from the baseline):
  1. source: Galmuri14 (1-dot lines, 14-row Hangul) when the style height needs no shrinking of it;
     otherwise Galmuri11-Bold at its own 11 rows and weight, each pixel xscale dots wide (shrinking a
     pixel font or thinning the bold one loses 뷁/쀍-class detail; checked in docs/qa/T3b.md);
  2. skeleton scale (Galmuri14): every font pixel moves to (x*fx, y*fy), neighbour pixels are joined by
     lines, so the 1-dot skeleton stays connected at any factor (fy = (height - stroke_y) / 13, fx = fy * xscale);
  3. weight (Galmuri14): grow stems right to stroke[0] dots and bars up to stroke[1] lines, but never into
     the last empty dot between two strokes (dense syllables keep their counters, open parts get full weight);
  4. layout by ink box + measured fill-to-fill spacing; 5. italic shear (slant dots per line);
  6. fill index per row from fill_rows (stretched over the Hangul body height), outline ring
     outline_size (x, y) in index outline (no ring when the spec has none), shadow (glyph + outline moved shadow_offset) in index shadow.
A spec may name its source `font` and Hangul height `body` (lines) itself; then that font's skeleton is used and
must not shrink. A map drawn on a layer the VDP2 shows `zoom` times wider is painted with zoomed(style, zoom).
Unmapped characters raise RenderError (no substitution)."""
import importlib.util
import math
import os
import tomllib

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
SKELETON_FONT, NATIVE_FONT = 'Galmuri14.bdf', 'Galmuri11-Bold.bdf'
HANGUL = range(0xAC00, 0xD7A4)
BAND_CHARS = list(HANGUL) + list(range(0x21, 0x7F))     # band height covers Hangul + printable ASCII


def _load_render():
    spec = importlib.util.spec_from_file_location('render', os.path.join(ROOT, 'tools', 'font', 'render.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


render = _load_render()
RenderError = render.RenderError
_fonts = {}


def load_style(path):
    with open(path, 'rb') as f:
        return tomllib.load(f)


def font(name):
    if name not in _fonts:
        _fonts[name] = render.load_bdf(os.path.join(ROOT, 'font', name))
    return _fonts[name]


def glyph_points(g):
    """Set of (x, y-up) font pixels of one load_bdf() glyph."""
    dwidth, w, h, xoff, yoff, rows = g
    return {(xoff + c, yoff + h - 1 - r) for r, bits in enumerate(rows) for c in range(w) if bits >> (w - 1 - c) & 1}


def rows_of(glyphs):
    """Hangul rows of a font (height of its syllable bitmaps)."""
    return max(glyphs[cp][2] for cp in HANGUL if cp in glyphs)


def zoomed(style, zoom):
    """The style for cels of a layer that the VDP2 shows zoom times wider: horizontal sizes divided by zoom."""
    if zoom == 1:
        return style
    out = {**style, 'xscale': style['xscale'] / zoom, 'slant': style['slant'] / zoom,
           'spacing': max(1, _round(style['spacing'] / zoom)),
           'stroke': [max(1, _round(style['stroke'][0] / zoom)), style['stroke'][1]]}
    if style.get('word_gap'):
        out['word_gap'] = _round(style['word_gap'] / zoom)
    for key in ('outline_size', 'shadow_offset'):
        if style.get(key):
            out[key] = [max(1, _round(style[key][0] / zoom)), style[key][1]]
    return out


def _round(v):
    return math.floor(v + 0.5)


def line(a, b):
    """Dots on the straight line a-b (inclusive)."""
    (x0, y0), (x1, y1) = a, b
    n = max(abs(x1 - x0), abs(y1 - y0))
    return {(_round(x0 + (x1 - x0) * i / n), _round(y0 + (y1 - y0) * i / n)) for i in range(n + 1)} if n else {a}


def skeleton(points, fx, fy):
    """Scale a 1-pixel-line glyph by (fx, fy) keeping it connected: 4-neighbours are always joined,
    diagonal neighbours only when no 4-path joins them (no filled corners)."""
    pos = {p: (_round(p[0] * fx), _round(p[1] * fy)) for p in points}
    out = set(pos.values())
    for (x, y), q in pos.items():
        for dx, dy in ((1, 0), (0, 1), (1, 1), (1, -1)):
            n = (x + dx, y + dy)
            if n not in pos or (dx and dy and ((x + dx, y) in pos or (x, y + dy) in pos)):
                continue
            out |= line(q, pos[n])
    return out


def grow(points, n, axis):
    """Thicken to n dots along axis 0 (stems grow right) or 1 (bars grow up) without joining two
    strokes: a dot is added only if the dot after it on that axis is empty, and the two dots diagonally
    after it are empty or belong to the same stroke (touch a set neighbour of the growing dot)."""
    pts = set(points)
    for _ in range(n - 1):
        add = set()
        for x, y in pts:
            ax, ay = (1, 0) if axis == 0 else (0, 1)
            t = (x + ax, y + ay)
            if t in pts or (x + 2 * ax, y + 2 * ay) in pts:
                continue
            near = [(x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1) if (i or j) and (x + i, y + j) in pts]
            side = [(x + 2 * ax + d * ay, y + 2 * ay + d * ax) for d in (-1, 1)]
            if all(q not in pts or any(abs(q[0] - u) <= 1 and abs(q[1] - v) <= 1 for u, v in near) for q in side):
                add.add(t)
        pts |= add
    return pts


def metrics(style):
    """Derived render geometry: font, scale factors, Hangul body height, band ascent/descent."""
    height, (sx, sy) = style.get('body', style['height']), style['stroke']
    name = style.get('font', SKELETON_FONT)
    rows = rows_of(font(name))
    fy = (height - sy) / (rows - 1)
    if 'font' in style and fy < 1:
        raise RenderError(f'{name}: body {height} with {sy}-line bars is smaller than the font')
    if fy >= 1:
        skel, body = True, _round((rows - 1) * fy) + sy
    else:
        name, skel, fy, sy = NATIVE_FONT, False, 1, 1
        rows = body = rows_of(font(name))
    glyphs = font(name)
    tops = [g[4] + g[2] - 1 for cp in BAND_CHARS if (g := glyphs.get(cp))]
    bottoms = [g[4] for cp in BAND_CHARS if (g := glyphs.get(cp))]
    return {'font': name, 'skeleton': skel, 'rows': rows, 'fx': fy * style['xscale'], 'fy': fy, 'body': body,
            'ascent': _round(max(tops) * fy) + sy - 1, 'descent': _round(min(bottoms) * fy)}


def glyph_body(g, style, m):
    """Body dots of one glyph in the style's scale and weight (see module doc 1-3)."""
    pts = glyph_points(g)
    if not m['skeleton']:
        xs = int(style['xscale'])
        return {(x * xs + i, y) for x, y in pts for i in range(xs)}
    return grow(grow(skeleton(pts, m['fx'], m['fy']), style['stroke'][0], 0), style['stroke'][1], 1)


def text_body(text, style, m):
    """{(x, y-up)} body dots of the laid-out, sheared text."""
    glyphs = font(m['font'])
    # unmeasured word gap: clearly wider than the letter spacing (the analyzer's threshold), half the height more
    space = style.get('word_gap') or 2 * style['spacing'] + _round(style['height'] * style['xscale'] / 4)
    body, pen = set(), 0
    for ch in text:
        if ch == ' ':
            pen += space - style['spacing']
            continue
        if ord(ch) not in glyphs:
            raise RenderError(f'character U+{ord(ch):04X} {ch!r} not in {m["font"]}')
        pts = glyph_body(glyphs[ord(ch)], style, m)
        if not pts:
            pen += space
            continue
        x0 = min(x for x, _ in pts)
        body |= {(x - x0 + pen, y) for x, y in pts}
        pen += max(x for x, _ in pts) - x0 + 1 + style['spacing']
    return {(x + _round(style['slant'] * y), y) for x, y in body}


def fill_index(style, m, y):
    """Gradient index for body row y (up from the baseline), fill_rows stretched over the Hangul body."""
    rows = style['fill_rows']
    if y < 0:
        return rows[-1]
    t = max(0, m['body'] - 1 - y)
    return rows[min(len(rows) - 1, t * len(rows) // m['body'])]


def paint_style(text, style):
    """({(x, y): index} in band coordinates (y down), info) for one line of text."""
    m = metrics(style)
    indices = list(style['fill_rows']) + [style[k] for k in ('outline', 'shadow') if style.get(k)]
    if any(not 1 <= v <= 15 for v in indices):
        raise RenderError('style palette index not in 1..15')
    ox, oy = style['outline_size'] if style.get('outline') else (0, 0)
    sdx, sdy = style.get('shadow_offset') or (0, 0)
    left = ox + max(0, _round(-style['slant'] * m['descent'])) + max(0, -sdx)
    top = oy + m['ascent'] + max(0, -sdy)
    body = {(x + left, top - y): fill_index(style, m, y) for x, y in text_body(text, style, m)}
    ring = {(x + dx, y + dy) for x, y in body for dx in range(-ox, ox + 1) for dy in range(-oy, oy + 1)}
    out = {}
    if style.get('shadow'):
        out.update({(x + sdx, y + sdy): style['shadow'] for x, y in ring | set(body)})
    if style.get('outline'):
        out.update({p: style['outline'] for p in ring})
    out.update(body)
    lines = m['ascent'] - m['descent'] + 1 + 2 * oy + abs(sdy)
    return out, {**m, 'lines': lines, 'baseline': top}


def render_style(text, style, max_cells=88):
    """(cels, map, info) for one line of text in a style; raises RenderError."""
    pixels, info = paint_style(text, style)
    profile = {'rows': -(-info['lines'] // render.CELL), 'xscale': 1, 'max_cells': max_cells}
    cels, cmap = render.to_cells(pixels, profile)
    return cels, cmap, info
