"""The code of the four-line pause box, its pointer list and the pausecmd component agree on their addresses."""
from pathlib import Path
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools/text'), str(ROOT / 'tools/pausecmd')]
import mkwrites  # noqa: E402
import pause_menu  # noqa: E402

LINES, CLEAR = 0x06033BC0, 0x06033C64           # the original routine that draws the lines, the routine behind it


class PauseMenu(unittest.TestCase):
    def test_line_routine_and_pointer_list_fill_the_original_one(self):
        code = dict(pause_menu.code())
        with open(ROOT / 'data/screens/pause.toml', 'rb') as f:
            lines = tomllib.load(f)['insert']['list']['G-340-59114']
        self.assertEqual(len(lines['maps']), 4)
        self.assertLessEqual(LINES + len(code[LINES]), lines['at'])
        self.assertEqual(lines['at'] + 16, CLEAR)
        self.assertIn(lines['at'].to_bytes(4, 'big'), code[LINES])

    def test_pausecmd_reads_the_last_line_from_the_handler(self):
        code = dict(pause_menu.code())
        _, body, labels = mkwrites.code(bytes(128), bytes(4))
        address = int.from_bytes(body[labels['L_lastline'] - mkwrites.BODY:][:4], 'big')
        self.assertEqual((code[address - 1][1], code[0x06042E86][1]), (3, 3))
        self.assertEqual(int.from_bytes(body[labels['L_drawbox'] - mkwrites.BODY:][:4], 'big'), LINES)


if __name__ == '__main__':
    unittest.main()
