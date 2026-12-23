"""tools/patch payload check on synthetic data (no game data).
Run: python -m unittest discover -s tests"""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location('make_patch', ROOT / 'tools/patch/make_patch.py')
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)
sys.path.insert(0, str(ROOT / 'tests'))
sys.path.insert(0, str(ROOT / 'tools' / 'disc'))
import test_disc  # noqa: E402
import rebuild  # noqa: E402

SAMPLE = """VCDIFF window number:         0
  Offset Code Type1 Size1  @Addr1 + Type2 Size2 @Addr2
  000000 019  CPY_0   1000 S@0
  001000 005  ADD        4
  001004 019  CPY_0 198996 S@1004
VCDIFF window number:         1
VCDIFF window at offset:      200000
  200000 000  RUN       10
  200010 120  ADD        2 + CPY_3     8 S@20
"""


class PatchTests(unittest.TestCase):
    def test_literals_parse(self):
        self.assertEqual(mp.literals(SAMPLE), [(1000, 4, 'ADD'), (200000, 10, 'RUN'), (200010, 2, 'ADD')])

    def test_literals_reject_offset_gap(self):
        with self.assertRaises(ValueError):
            mp.literals(SAMPLE.replace('001004 019', '001005 019'))

    def test_allowed_includes_sector_edc_ecc(self):
        allowed = mp.allowed_ranges([[2352 * 3 + 100, 2352 * 3 + 104]])
        self.assertEqual(allowed, [[2352 * 3 + 100, 2352 * 3 + 104], [2352 * 3 + 2064, 2352 * 4]])
        self.assertEqual(mp.outside([(2352 * 3 + 100, 4, 'ADD'), (2352 * 3 + 2100, 50, 'ADD')], allowed), [])
        self.assertEqual(len(mp.outside([(2352 * 3 + 99, 4, 'ADD')], allowed)), 1)
        self.assertEqual(len(mp.outside([(2352 * 3 + 104, 1, 'RUN')], allowed)), 1)

    @unittest.skipUnless(shutil.which('xdelta3'), 'xdelta3 not installed')
    def test_xdelta_payload_on_synthetic_track(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, 'src.bin')
            with open(src, 'wb') as f:
                f.write(test_disc.build_track())
            files = os.path.join(d, 'files')
            test_disc.discfs.extract(src, files)
            path = Path(files, 'FILE1.DAT')
            data = bytearray(path.read_bytes())
            data[100:108] = b'\xa5' * 8
            path.write_bytes(data)
            tgt = os.path.join(d, 'tgt.bin')
            rebuild.rebuild(src, files, tgt)
            patch = os.path.join(d, 'p.xdelta')
            subprocess.run(['xdelta3', '-e', '-9', '-S', 'none', '-A', '-f', '-s', src, tgt, patch], check=True)
            start = 20 * 2352 + 16 + 100
            mp.check_payload(patch, [[start, start + 8]])
            with self.assertRaisesRegex(ValueError, 'literal outside'):
                mp.check_payload(patch, [])


if __name__ == '__main__':
    unittest.main()
