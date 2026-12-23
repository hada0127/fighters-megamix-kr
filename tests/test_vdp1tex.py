"""Synthetic, copyright-free RGB555 codec checks."""
import importlib.util
from pathlib import Path
import unittest

from PIL import Image

spec = importlib.util.spec_from_file_location('vdp1tex', Path(__file__).parents[1] / 'tools/gfx/vdp1tex.py')
tex = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tex)


class TextureTests(unittest.TestCase):
    def test_all_words_round_trip(self):
        raw = b''.join(i.to_bytes(2, 'little') for i in range(65536))
        self.assertEqual(tex.encode(tex.decode(raw, 0, 256, 256)), raw)

    def test_rectangle_preserves_other_bytes(self):
        raw = b'head' + bytes.fromhex('00 00 ff ff') + b'tail'
        self.assertEqual(tex.replace(raw, 4, tex.decode(raw, 4, 2, 1)), raw)

    def test_unrepresentable_color_rejected(self):
        with self.assertRaisesRegex(ValueError, 'RGB555'):
            tex.encode(Image.new('RGBA', (1, 1), (1, 0, 0, 255)))


if __name__ == '__main__':
    unittest.main()
