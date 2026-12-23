"""tools/text/training_moves.py on made-up pictures (no game data), and the committed lists against their maps."""
import os
import struct
import sys
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[:0] = [os.path.join(ROOT, 'tools', 'text')]
import insert  # noqa: E402
import training_moves as t  # noqa: E402
from blocks import vdp2  # noqa: E402


def drawn(cels, maps, width, move):
    """{(x, y): dot} of a map, read as the game does."""
    cells, n = vdp2.decode_cells(cels, 4), width * t.ROWS
    entries = struct.unpack_from(f'>{n}H', maps, 2 * n * move)
    return {(i % width * 8 + d % 8, i // width * 8 + d // 8): v for i, e in enumerate(entries)
            for d, v in enumerate(cells[e]) if v}


class PackTests(unittest.TestCase):
    def test_every_picture_is_kept_and_only_moved_sideways(self):
        pictures = [t.text_dots(s) for s in ('호스이', '쇼타이', '', '호스이')]
        placed = t.fitted(pictures, 48)
        cels, maps = t.packed(placed, 48)
        self.assertEqual(cels[:32], bytes(32))
        self.assertEqual(len(maps), 4 * 288)
        for move, picture in enumerate(pictures):
            self.assertIn(drawn(cels, maps, 48, move), [{(x + left, y): v for (x, y), v in picture.items()}
                                                         for left in t.LEFTS])

    def test_start_columns_save_cels(self):
        pictures = [{(x, 8): 1 for x in range(8)}, {(x, 8): 1 for x in range(1, 9)}]       # equal cels one dot apart
        with mock.patch.object(t, 'LEFTS', (3, 2)):
            self.assertEqual(len(t.packed(t.fitted(pictures, 48), 48)[0]) // 32, 3)

    def test_text_outside_the_map(self):
        with self.assertRaises(ValueError):
            t.cells({(384, 0): 1}, 0, 48)


class IconTests(unittest.TestCase):
    def test_icons_of_a_condition_follow_the_korean_text(self):
        original = {(x, y): 1 for x in range(3) for y in range(4)} | {(20, 5): 2, (21, 5): 9, (22, 5): 2}
        cels, maps = t.packed([t.cells(original, 0, 64)], 64)
        part = {'tiles': 0, 'maps': len(cels)}
        self.assertEqual(t.original_icons(cels + maps, part, 64, 0), {(0, 5): 2, (1, 5): 9, (2, 5): 2})
        [picture] = t.pictures([{'c': '근접 →P'}], 'c', cels + maps, part, 64)
        text = t.text_dots('근접')
        self.assertEqual({p: v for p, v in picture.items() if p in text}, text)
        self.assertEqual(sorted(v for p, v in picture.items() if p not in text), [2, 2, 9])


class ListTests(unittest.TestCase):
    def test_longest_texts_fit(self):
        folder = os.path.join(ROOT, 'text', 'movelist')
        rows = [r for f in os.listdir(folder) if f.endswith('.csv') for r in insert.read_csv(os.path.join(folder, f))]
        for _, column, width, _ in t.PARTS:
            for text in sorted({t.ICONS.sub('', r[column]) for r in rows}, key=len)[-5:]:
                t.cells(t.text_dots(text), max(t.LEFTS), width)


if __name__ == '__main__':
    unittest.main()
