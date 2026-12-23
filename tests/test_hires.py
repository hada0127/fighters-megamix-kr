"""patches/hires: writes.toml must carry exactly the bytes of the assembled hires.s (no game data).
Run: python -m unittest discover -s tests"""
import os
import sys
import tomllib
import unittest

ROOT = os.path.join(os.path.dirname(__file__), '..')
sys.path.insert(0, os.path.join(ROOT, 'tools', 'asm'))
import sh2asm  # noqa: E402

EXE_BASE = 0x06004000


class HiresPatchTest(unittest.TestCase):
    def test_writes_match_source(self):
        with open(os.path.join(ROOT, 'patches', 'hires', 'hires.s')) as f:
            segs = sh2asm.assemble(f.read())
        with open(os.path.join(ROOT, 'patches', 'hires', 'writes.toml'), 'rb') as f:
            writes = tomllib.load(f)['write']
        got = sorted((w['offset'] + EXE_BASE, bytes.fromhex(w['data'])) for w in writes)
        self.assertEqual(got, sorted(segs))
        self.assertTrue(all(w['file'] == '1ST_READ.DAT' and w['writer'] == 'hires' for w in writes))


if __name__ == '__main__':
    unittest.main()
