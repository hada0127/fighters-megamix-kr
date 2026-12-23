"""writes.toml of the hires, unlock and soundreplay components must carry exactly the bytes of their assembled source (no game data).
Run: python -m unittest discover -s tests"""
import os
import sys
import tomllib
import unittest

ROOT = os.path.join(os.path.dirname(__file__), '..')
sys.path.insert(0, os.path.join(ROOT, 'tools', 'asm'))
import sh2asm  # noqa: E402

EXE_BASE = 0x06004000


def load(name):
    """(assembled segments, writes to 1ST_READ.DAT) of a component."""
    folder = os.path.join(ROOT, 'patches', name)
    with open(os.path.join(folder, name + '.s')) as f:
        segs = sh2asm.assemble(f.read())
    with open(os.path.join(folder, 'writes.toml'), 'rb') as f:
        writes = [w for w in tomllib.load(f)['write'] if w['file'] == '1ST_READ.DAT']
    return sorted(segs), sorted((w['offset'] + EXE_BASE, bytes.fromhex(w['data'])) for w in writes)


class PatchSourceTest(unittest.TestCase):
    def test_hires(self):
        segs, writes = load('hires')
        self.assertEqual(writes, segs)

    def test_unlock(self):
        [(start, code)], writes = load('unlock')
        self.assertEqual(writes, [(start, code), (0x060205E8, start.to_bytes(4, 'big'))])

    def test_soundreplay(self):
        segs, writes = load('soundreplay')
        self.assertEqual(writes, segs)


if __name__ == '__main__':
    unittest.main()
