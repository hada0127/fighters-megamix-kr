"""Style analyzer + styled renderer: synthetic blocks/glyphs, plus the committed specs with the real fonts."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).parents[1]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sa = load('style_analyze', 'tools/font/style_analyze.py')
st = load('styled', 'tools/font/styled.py')

OUTLINE, SHADOW = 8, 9
GRADIENT = {5: 1, 6: 2, 7: 2, 8: 2, 9: 2, 10: 3, 11: 3, 12: 3, 13: 3, 14: 3}   # row -> fill index


def synthetic_block(slant=0.0, shadow=True):
    """Two 'T' letters (bar 9x1 on row 5, stem 3 wide rows 6-14, 2 dots apart), per-row gradient,
    1-dot outline ring, optional shadow at (+1, +1), rows sheared by slant dots per line above row 14."""
    fill = {}
    for left in (6, 17):
        fill.update({(left + i, 5): GRADIENT[5] for i in range(9)})
        fill.update({(left + 3 + i, y): GRADIENT[y] for i in range(3) for y in range(6, 15)})
    fill = {(x + round(slant * (14 - y)), y): v for (x, y), v in fill.items()}
    ring = {(x + dx, y + dy) for x, y in fill for dx in (-1, 0, 1) for dy in (-1, 0, 1)} - set(fill)
    grid = [[0] * 40 for _ in range(22)]
    if shadow:
        for x, y in ring | set(fill):
            grid[y + 1][x + 1] = SHADOW
    for x, y in ring:
        grid[y][x] = OUTLINE
    for (x, y), v in fill.items():
        grid[y][x] = v
    return grid


class TestMeasure(unittest.TestCase):
    def test_synthetic_block(self):
        m = sa.measure(synthetic_block())
        self.assertEqual((m['cap_height'], m['x_height'], m['baseline'], m['left']), (10, 10, 14, 5))
        self.assertEqual(m['stroke'], [3, 1])
        self.assertEqual(m['slant'], 0.0)
        self.assertEqual(m['spacing'], 2)
        self.assertEqual(m['fill_rows'], [GRADIENT[y] for y in range(5, 15)])
        self.assertEqual((m['outline'], m['outline_size']), (OUTLINE, [1, 1]))
        self.assertEqual((m['shadow'], m['shadow_offset']), (SHADOW, [1, 1]))

    def test_flat_text_has_no_outline(self):
        grid = [[7 if 2 <= x < 5 and 1 <= y < 9 else 0 for x in range(8)] for y in range(10)]
        m = sa.measure(grid)
        self.assertEqual((m['outline'], m['outline_size'], m['fill_rows'], m['stroke']), (None, None, [7] * 8, [3, 1]))
        px, _ = st.paint_style('가', {'family': 'f', 'height': 23, 'xscale': 1, 'stroke': [3, 2], 'slant': 0.0,
                                      'spacing': 2, 'fill_rows': [7]})
        self.assertEqual(set(px.values()), {7})

    def test_no_shadow(self):
        m = sa.measure(synthetic_block(shadow=False))
        self.assertIsNone(m['shadow'])
        self.assertEqual(m['outline'], OUTLINE)

    def test_slant(self):
        m = sa.measure(synthetic_block(slant=0.5))
        self.assertAlmostEqual(m['slant'], 0.5, delta=0.05)
        self.assertEqual(m['stroke'][0], 3)          # horizontal runs survive the shear

    def test_background_indices_ignored(self):
        grid = synthetic_block(shadow=False)
        for y in range(0, 22, 2):                    # dither of index 4 across empty dots
            for x in range(y % 4, 40, 4):
                grid[y][x] = grid[y][x] or 4
        self.assertEqual(sa.measure(grid, background=(4,))['fill_rows'], [GRADIENT[y] for y in range(5, 15)])

    def test_stroke_weight(self):
        bar = {(x, y) for x in range(10) for y in range(2)}       # 20 dots, 24 edges -> 2*20/24
        self.assertEqual(sa.stroke_weight(bar), round(40 / 24, 2))

    def test_empty_block_fails(self):
        with self.assertRaises(ValueError):
            sa.measure([[0] * 4 for _ in range(4)])

    def test_toml_round_trip(self):
        style = {'family': 'x', 'height': 9, 'slant': 0.25, 'fill_rows': [1, 2], 'shadow': None,
                 'palette_labels': ['a "b"']}
        data = tomllib.loads(sa.to_toml('x', style, [{'label': 'n', 'rect': [1, 2, 3, 4]}]))
        self.assertEqual({k: data[k] for k in ('family', 'height', 'slant', 'fill_rows', 'palette_labels')},
                         {k: style[k] for k in ('family', 'height', 'slant', 'fill_rows', 'palette_labels')})
        self.assertNotIn('shadow', data)
        self.assertEqual(data['block'], [{'label': 'n', 'rect': [1, 2, 3, 4]}])


def connected(points):
    return len(sa.components(points)) == 1


class TestStyled(unittest.TestCase):
    def test_skeleton_scaling_stays_connected(self):
        l_shape = {(0, y) for y in range(5)} | {(x, 0) for x in range(5)}
        diag = {(i, i) for i in range(5)}
        for f in (1.0, 1.385, 1.6, 2.2):
            for shape in (l_shape, diag):
                out = st.skeleton(shape, f, f)
                self.assertTrue(connected(out), (f, shape))
                self.assertEqual(max(y for _, y in out), round(4 * f))

    def test_skeleton_no_corner_fill(self):
        # an L corner (4-joined) must not also get the diagonal shortcut
        self.assertEqual(st.skeleton({(0, 0), (1, 0), (1, 1)}, 2, 2), {(0, 0), (1, 0), (2, 0), (2, 1), (2, 2)})

    def test_grow_keeps_one_dot_gaps(self):
        two = {(0, y) for y in range(4)} | {(2, y) for y in range(4)}       # "#.#"
        grown = st.grow(two, 3, 0)
        self.assertFalse(any((1, y) in grown for y in range(4)))
        self.assertTrue(all((3, y) in grown and (4, y) in grown for y in range(4)))
        bars = {(x, 0) for x in range(4)} | {(x, 3) for x in range(4)}       # 2 empty lines apart
        grown = st.grow(bars, 3, 1)
        self.assertTrue(all((x, 1) in grown and (x, 2) not in grown for x in range(4)))

    def test_fill_index_stretch(self):
        style = {'fill_rows': [1, 2, 3]}
        m = {'body': 6}
        self.assertEqual([st.fill_index(style, m, y) for y in range(5, -2, -1)], [1, 1, 2, 2, 3, 3, 3])

    def style(self, **kw):
        base = {'family': 't', 'height': 23, 'xscale': 1, 'stroke': [4, 3], 'slant': 0.0, 'spacing': 3,
                'fill_rows': [2, 3, 4, 5, 6, 7], 'outline': 8, 'outline_size': [1, 1]}
        return {**base, **kw}

    def test_font_choice(self):
        self.assertEqual(st.metrics(self.style())['font'], 'Galmuri14.bdf')
        m = st.metrics(self.style(height=10, stroke=[2, 1], xscale=2))
        self.assertEqual((m['font'], m['body'], m['fx']), ('Galmuri11-Bold.bdf', 11, 2))

    def test_paint_layers_and_band(self):
        style = self.style(shadow=9, shadow_offset=[1, 1])
        px, info = st.paint_style('가', style)
        self.assertEqual(set(px.values()), {2, 3, 4, 5, 6, 7, 8, 9})
        self.assertEqual(info['body'], 23)
        ys = [y for (_, y), v in px.items() if v not in (8, 9)]
        self.assertEqual(max(ys), info['baseline'])                  # Hangul sits on the baseline
        self.assertEqual(max(ys) - min(ys) + 1, 23)                  # ... and is the style height
        self.assertTrue(all(0 <= y < info['lines'] for _, y in px))

    def test_slant_shifts_top_right(self):
        lean, info = st.paint_style('ㅣ', self.style(slant=0.5))

        def left(y):
            return min(x for (x, yy), v in lean.items() if yy == y and v != 8)
        self.assertEqual(left(info['baseline'] - 20) - left(info['baseline']), 10)   # 0.5 dot per line

    def test_unmapped_glyph_fails(self):
        with self.assertRaisesRegex(st.RenderError, 'U\\+2603'):
            st.paint_style('가☃', self.style())

    def test_bad_index_fails(self):
        with self.assertRaises(st.RenderError):
            st.paint_style('가', self.style(outline=16))


class TestSpecs(unittest.TestCase):
    """The committed data/styles/*.toml render complex syllables with exactly their own indices."""
    def test_committed_specs(self):
        paths = sorted((ROOT / 'data/styles').glob('*.toml'))
        self.assertGreaterEqual(len(paths), 5)
        for p in paths:
            style = st.load_style(p)
            text = '뷁쀍 꿇훑 읊 1P' if style['height'] < 40 else '뷁'       # a line is at most 88 cells wide
            cels, cmap, info = st.render_style(text, style)
            used = {v for c in cels for v in c} - {0}
            extra = {style[k] for k in ('outline', 'shadow') if style.get(k)}
            self.assertTrue(used <= set(style['fill_rows']) | extra, p.name)
            self.assertTrue(not style.get('outline') or style['outline'] in used, p.name)
            self.assertEqual(len(cmap), -(-info['lines'] // 8), p.name)
            self.assertGreaterEqual(info['body'], min(style['height'], 11), p.name)

    def test_cli_style(self):
        with tempfile.TemporaryDirectory() as d:
            base = os.path.join(d, 'x')
            cmd = [sys.executable, str(ROOT / 'tools/font/render.py'), '--style',
                   str(ROOT / 'data/styles/movename.toml'), '--out', base, '--text']
            ok = subprocess.run(cmd + ['요우젠타이'], capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertEqual(len(Path(base + '.cel').read_bytes()) % 32, 0)
            os.remove(base + '.cel')
            bad = subprocess.run(cmd + ['요\U0001F600'], capture_output=True, text=True)
            self.assertEqual(bad.returncode, 1)
            self.assertFalse(os.path.exists(base + '.cel'))


if __name__ == '__main__':
    unittest.main()
