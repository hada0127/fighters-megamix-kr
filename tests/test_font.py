import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location('render', ROOT / 'tools/font/render.py')
render = importlib.util.module_from_spec(spec)
spec.loader.exec_module(render)

# Two synthetic glyphs: 'A' = 2x2 block on the baseline, 'B' = one dot 1 below the baseline.
BDF = """STARTFONT 2.1
FONT synthetic
CHARS 2
STARTCHAR A
ENCODING 65
DWIDTH 4 0
BBX 2 2 0 0
BITMAP
C0
C0
ENDCHAR
STARTCHAR B
ENCODING 66
DWIDTH 3 0
BBX 1 1 1 -1
BITMAP
80
ENDCHAR
ENDFONT
"""
PROFILE = {'xscale': 1, 'rows': 1, 'baseline': 3, 'max_cells': 2}


def synthetic_glyphs():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 's.bdf')
        Path(p).write_text(BDF)
        return render.load_bdf(p)


class TestFont(unittest.TestCase):
    def test_load_bdf(self):
        g = synthetic_glyphs()
        self.assertEqual(g[65], (4, 2, 2, 0, 0, [3, 3]))
        self.assertEqual(g[66], (3, 1, 1, 1, -1, [1]))

    def test_glyph_dots_placement(self):
        dots = render.glyph_dots('AB', synthetic_glyphs(), 's', 3)
        self.assertEqual(dots, {(2, 2), (3, 2), (2, 3), (3, 3), (7, 4)})

    def test_unmapped_glyph_fails(self):
        with self.assertRaisesRegex(render.RenderError, 'U\\+0043'):
            render.glyph_dots('AC', synthetic_glyphs(), 's', 3)

    def test_paint_layers(self):
        px = render.paint({(5, 5)}, fg=1, outline=2, shadow=3)
        self.assertEqual(px[(5, 5)], 1)
        self.assertEqual(px[(4, 4)], 2)
        self.assertEqual(px[(7, 7)], 3)
        self.assertEqual(len(px), 9 + 5)          # 3x3 body + shadow dots not under it
        self.assertEqual(render.paint({(5, 5)}, 1, None, None), {(5, 5): 1})

    def test_to_cells_dedup_and_map(self):
        # two identical 8x8 halves of one row -> one cel; xscale 2 doubles the dot
        px = {(0, 0): 1, (4, 0): 1}
        cels, cmap = render.to_cells(px, dict(PROFILE, xscale=2))
        self.assertEqual(cmap, [[0, 0]])
        self.assertEqual(cels[0][:2], [1, 1])
        self.assertEqual(cels[0][2:], [0] * 62)

    def test_to_cells_limits(self):
        with self.assertRaisesRegex(render.RenderError, 'limit 2'):
            render.to_cells({(16, 0): 1}, PROFILE)
        with self.assertRaisesRegex(render.RenderError, 'band'):
            render.to_cells({(0, 8): 1}, PROFILE)
        with self.assertRaisesRegex(render.RenderError, 'band'):
            render.to_cells({(-1, 0): 1}, PROFILE)

    def test_profiles_real_font(self):
        text = '뷁쀍 꿇 Akira 1P'
        for name, p in render.PROFILES.items():
            cels, cmap = render.render(text, name, 1, 2, 3)
            self.assertEqual(len(cmap), p['rows'])
            self.assertLessEqual(len(cmap[0]), p['max_cells'])
            self.assertEqual(len(cels), len({tuple(c) for c in cels}))
            self.assertEqual(set(v for c in cels for v in c), {0, 1, 2, 3})

    def test_all_hangul_fit_band(self):
        # every Hangul syllable and printable ASCII glyph, with outline and shadow, stays inside the band
        for name, font in (('menu_hi', 'Galmuri14.bdf'), ('menu_lo', 'Galmuri11-Bold.bdf')):
            glyphs = render.load_bdf(str(ROOT / 'font' / font))
            p = render.PROFILES[name]
            for c in list(range(0xAC00, 0xD7A4)) + list(range(0x20, 0x7F)):
                dots = render.glyph_dots(chr(c), glyphs, font, p['baseline'])
                render.to_cells(render.paint(dots, 1, 2, 3), p)

    def test_movename_width_limit(self):
        with self.assertRaisesRegex(render.RenderError, 'limit 44'):
            render.render('가' * 30, 'movename', 1)

    def test_bad_palette_index(self):
        with self.assertRaises(render.RenderError):
            render.render('가', 'menu_hi', 16)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            base = os.path.join(d, 'x')
            cmd = [sys.executable, str(ROOT / 'tools/font/render.py'), '--profile', 'menu_hi', '--fg', '1',
                   '--outline', '2', '--out', base, '--text']
            ok = subprocess.run(cmd + ['대전'], capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            data = Path(base + '.cel').read_bytes()
            self.assertEqual(len(data) % 32, 0)
            os.remove(base + '.cel')
            bad = subprocess.run(cmd + ['대전\U0001F600'], capture_output=True, text=True)
            self.assertEqual(bad.returncode, 1)
            self.assertIn('U+1F600', bad.stderr)
            self.assertFalse(os.path.exists(base + '.cel'))


if __name__ == '__main__':
    unittest.main()
