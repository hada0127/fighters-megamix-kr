"""tools/text/glyph_font.py on a synthetic font (no game data)."""
import os
import struct
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'tools', 'text'))
import blocks  # noqa: E402
import glyph_font  # noqa: E402
from blocks import vdp2  # noqa: E402

CONFIG = {'glyphs': 3, 'cell': [1, 2], 'base': 0x40, 'alias': {'@': ' '}, 'strings': [[0x06004060, 0x06004080]]}


def font():
    """(block, exe, chunk): letters ' ' A B of 1x2 cells, strings "AB@@" and "@BA@" at exe 0x60."""
    cels = vdp2.encode_cells([[v] * 64 for v in range(3)], 4)
    chunk = cels + struct.pack('>6H', 0, 0, 1, 1, 2, 2)
    exe = bytearray(0x80)
    struct.pack_into('>I', exe, 0x10, blocks.LWRAM + len(cels))
    struct.pack_into('>4I', exe, 0x20, 1 << 16, len(cels), blocks.EXE_BASE + 0x10, blocks.LWRAM)
    exe[0x60:0x6A] = b'AB@@\0@BA@\0'
    return blocks.Block('G-1-0', 1, blocks.EXE_BASE + 0x20, bytes(exe), chunk), bytes(exe), chunk


def paint(syllable, w, h):
    return [[7] * (w * 8) for _ in range(h * 8)]


class PadTests(unittest.TestCase):
    def test_alignment_follows_the_slot(self):
        self.assertEqual([glyph_font.pad('xy', s) for s in ('ABCD', 'AB  ', '  AB', ' AB ', 'A   ')],
                         ['xy  ', 'xy  ', '  xy', ' xy ', 'xy  '])
        self.assertEqual(glyph_font.pad('xy', 'ABCD', True), ' xy ')
        with self.assertRaisesRegex(ValueError, 'longer'):
            glyph_font.pad('xyz', 'AB')


class ExtendTests(unittest.TestCase):
    def test_new_letter_and_strings(self):
        block, exe, chunk = font()
        rows = [{'source_text': 'AB', 'ko': '가'}, {'source_text': 'BA', 'ko': 'A가'}]
        cells, maps, changes = glyph_font.extend(block, {blocks.EXE: (blocks.EXE_BASE, exe)}, chunk, CONFIG, rows, paint)
        self.assertEqual((len(cells), cells[3]), (4, [7] * 64))                 # both halves are the same cel
        self.assertEqual(maps, {96: struct.pack('>8H', 0, 0, 1, 1, 2, 2, 3, 3)})
        self.assertEqual(changes, [(blocks.EXE, 0x60, b'AB@@', b'C@@@'), (blocks.EXE, 0x65, b'@BA@', b'@AC@')])

    def test_strings_of_the_overlay_file(self):
        block, exe, chunk = font()
        code = {blocks.EXE: (blocks.EXE_BASE, exe), blocks.SEL: (blocks.SEL_BASE, b'\0' * 8 + b'BA\0')}
        config = {**CONFIG, 'strings': [[blocks.SEL_BASE + 4, blocks.SEL_BASE + 11]]}
        changes = glyph_font.extend(block, code, chunk, config, [{'source_text': 'BA', 'ko': '가'}], paint)[2]
        self.assertEqual(changes, [(blocks.SEL, 8, b'BA', b'C@')])

    def test_size_field_that_runs_over_the_table(self):
        block, exe, chunk = font()
        exe = bytearray(exe)
        struct.pack_into('>I', exe, 0x24, len(chunk) // 32 * 32 + 32)
        block = blocks.Block('G-1-0', 1, blocks.EXE_BASE + 0x20, bytes(exe), chunk + bytes(52))
        cells, _, _ = glyph_font.extend(block, {blocks.EXE: (blocks.EXE_BASE, bytes(exe))}, chunk, CONFIG,
                                        [{'source_text': 'AB', 'ko': '가'}], paint)
        self.assertEqual((len(cells), block.cels.size), (4, 96))

    def test_text_missing_in_the_executable(self):
        block, exe, chunk = font()
        with self.assertRaisesRegex(ValueError, "not found.*'ZZ'"):
            glyph_font.extend(block, {blocks.EXE: (blocks.EXE_BASE, exe)}, chunk, CONFIG, [{'source_text': 'ZZ', 'ko': 'A'}], paint)


class RedrawTests(unittest.TestCase):
    def test_letters_replaced_in_place(self):
        block, _, _ = font()
        config = {'word': '가', 'cell': [1, 2], 'first': 1, 'exe': [[0x06004060, '4142', '4100']]}
        cells, changes = glyph_font.redraw(block, config, [{'ko': '1P 가'}], paint)
        self.assertEqual([c[0] for c in cells], [0, 7, 7])
        self.assertEqual(changes, [(0x60, b'AB', b'A\0')])
        with self.assertRaisesRegex(ValueError, 'do not end with'):
            glyph_font.redraw(block, config, [{'ko': '나'}], paint)


if __name__ == '__main__':
    unittest.main()
