"""tools/text/dynamic_gzip.py against zlib's reader."""
import gzip
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'text'))
import dynamic_gzip  # noqa: E402


class CompressTests(unittest.TestCase):
    def check(self, raw):
        data = dynamic_gzip.compress(raw)
        self.assertEqual(gzip.decompress(data), raw)
        self.assertEqual(data[10] & 7, 0b101)           # one last block, dynamic Huffman codes
        return len(data)

    def test_short_inputs(self):
        for raw in (b'', b'a', b'ab', b'\0' * 5, bytes(range(40)), b'\0\5\0\1\0\x4a\0\x4b'):
            self.check(raw)

    def test_long_runs_and_far_matches(self):
        self.check(b'\0' * 1000)
        self.check(bytes(range(256)) * 3 + b'x' * 258 + bytes(range(256)))

    def test_skewed_counts_keep_the_length_limits(self):
        fibonacci = [1, 1]
        while len(fibonacci) < 20:
            fibonacci.append(sum(fibonacci[-2:]))
        lengths = dynamic_gzip.code_lengths(dict(enumerate(fibonacci)), 20, 7)
        self.assertLessEqual(max(lengths), 7)
        self.assertEqual(sum(2 ** -n for n in lengths), 1)

    def test_random_maps(self):
        rng = random.Random(1)
        for size in (12, 44, 340, 1200):
            raw = b''.join(rng.randrange(60).to_bytes(2, 'big') for _ in range(size // 2))
            self.assertLess(self.check(raw), size + 60)


if __name__ == '__main__':
    unittest.main()
