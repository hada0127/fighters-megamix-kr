"""tools/patch on synthetic data (no game data): payload check, output staging, applying to a small disc set.
Run: python -m unittest discover -s tests"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location('make_patch', ROOT / 'tools/patch/make_patch.py')
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)
sys.path.insert(0, str(ROOT / 'tests'))
sys.path.insert(0, str(ROOT / 'tools' / 'disc'))
import test_disc  # noqa: E402
import rebuild  # noqa: E402
import apply_patch as ap  # noqa: E402  (tools/patch, on the path since make_patch)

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
        self.assertEqual(mp.literals(SAMPLE, 200020), [(1000, 4, 'ADD'), (200000, 10, 'RUN'), (200010, 2, 'ADD')])

    def test_literals_reject_offset_gap(self):
        with self.assertRaises(ValueError):
            mp.literals(SAMPLE.replace('001004 019', '001005 019'), 200020)

    def test_literals_must_cover_the_whole_target(self):
        for text in ('', SAMPLE[:SAMPLE.index('  200010')]):
            with self.assertRaisesRegex(ValueError, 'printdelta covers'):
                mp.literals(text, 200020)

    def test_literals_reject_unknown_rows(self):
        for row in ('  200020 000  XOR        4', '  200020 001  ADD        4 trailing', 'xdelta3: unexpected'):
            with self.assertRaisesRegex(ValueError, 'not understood'):
                mp.literals(SAMPLE + row + '\n', 200024)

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
            source, target = Path(src).read_bytes(), Path(tgt).read_bytes()
            start = 20 * 2352 + 16 + 100
            ranges = [[start - 40, start + 40]]                 # wider than the change: the rest must be copied
            patch = Path(d, 'p.xdelta')
            patch.write_bytes(mp.vcdiff.encode(source, target, 2352, mp.allowed_ranges(ranges)))
            mp.check_payload(patch, source, target, ranges)
            back = Path(d, 'back.bin')
            subprocess.run(['xdelta3', '-d', '-f', '-s', src, patch, back], check=True)
            self.assertEqual(back.read_bytes(), target)
            with self.assertRaisesRegex(ValueError, 'literal outside'):
                mp.check_payload(patch, source, target, [])
            with self.assertRaisesRegex(ValueError, 'occur in the source'):
                mp.check_payload(patch, source + target, target, ranges)
            with self.assertRaisesRegex(ValueError, 'differs outside'):
                mp.vcdiff.encode(source, target, 2352, [])

    @unittest.skipUnless(shutil.which('xdelta3'), 'xdelta3 not installed')
    def test_moved_and_repeated_data_across_windows(self):
        rnd = random.Random(1)
        source = rnd.randbytes(40000)
        new = rnd.randbytes(300)
        target = bytearray(source)
        target[5000:9000] = source[20000:24000]                 # moved
        target[12000:12300] = target[30000:30300] = new         # repeated
        target[16380:16390] = bytes(10)                         # across a window end
        ranges = [[5000, 9000], [12000, 12300], [16380, 16390], [30000, 30300]]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(mp.vcdiff, 'WINDOW', 16384):
            src, patch, back = (Path(d, n) for n in 'spb')
            src.write_bytes(source)
            patch.write_bytes(mp.vcdiff.encode(source, bytes(target), 2352, ranges))
            subprocess.run(['xdelta3', '-d', '-f', '-s', src, patch, back], check=True)
            self.assertEqual(back.read_bytes(), target)
            self.assertLess(patch.stat().st_size, 900)


def tree(folder):
    """{relative path: bytes} of every file, link and folder below a folder."""
    return {str(p.relative_to(folder)): p.read_bytes() if p.is_file() else None for p in Path(folder).rglob('*')}


class Disc:
    """A 43-file disc set, a product build of it and its patch, all synthetic, below `root`."""

    def __init__(self, root):
        self.root, self.src = Path(root), Path(root, 'rom', 'Fighters Megamix (USA)')
        self.src.mkdir(parents=True)
        self.track = os.path.basename(mp.TRACK01)
        self.src.joinpath(self.track).write_bytes(test_disc.build_track())
        self.src.joinpath('Fighters Megamix (USA).cue').write_text('cue')
        for i in range(2, 43):
            self.src.joinpath(f'Fighters Megamix (USA) (Track {i:02}).bin').write_bytes(bytes([i]) * 50)
        self.sums = Path(root, 'SUMS')
        self.sums.write_text(''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  Fighters Megamix (USA)/{p.name}\n'
                                     for p in sorted(self.src.iterdir())))
        files = Path(root, 'files')
        test_disc.discfs.extract(self.src / self.track, files)
        path = files / 'FILE1.DAT'
        path.write_bytes(b'\xa5' * 8 + path.read_bytes()[8:])
        self.out = Path(root, 'out')
        product = self.out / 'disc' / self.track
        rebuild.rebuild(self.src / self.track, files, product)
        self.product = product.read_bytes()
        self.manifest = {'source_sha256': ap.sha256(self.src / self.track), 'result_sha256': ap.sha256(product),
                         'track_ranges': [[20 * 2352 + 16, 20 * 2352 + 24]]}
        product.with_name('build.json').write_text(json.dumps(self.manifest))
        self.patch = self.out / 'patch' / 'p.xdelta'

    def make(self):
        with mock.patch.object(mp.verify_source, 'SUMS', self.sums), contextlib.redirect_stdout(io.StringIO()):
            return mp.make_patch(self.root / 'rom', self.out, 'p')

    def apply(self, out):
        return ap.apply_patch(self.root / 'rom', self.patch, out)


class StagedTests(unittest.TestCase):
    def test_failed_install_restores_every_file(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, 'out')
            out.mkdir()
            out.joinpath('b').write_text('old b')
            real = os.replace

            def replace(a, b):
                if (Path(a).parent.name, Path(a).name) == ('new', 'c'):
                    raise OSError('disk')
                real(a, b)
            with mock.patch.object(ap.os, 'replace', replace), self.assertRaisesRegex(OSError, 'disk'):
                with ap.staged(out) as new:
                    for name in 'abc':
                        Path(new, name).write_text('new ' + name)
            self.assertEqual(tree(out), {'b': b'old b'})

    def test_folder_in_the_way_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, 'out')
            out.joinpath('b').mkdir(parents=True)
            out.joinpath('b', 'mine').write_text('mine')
            out.joinpath('a').write_text('old a')
            had = tree(out)
            with self.assertRaisesRegex(ValueError, 'is a folder'):
                with ap.staged(out) as new:
                    for name in 'ab':
                        Path(new, name).write_text('new')
            self.assertEqual(tree(out), had)

    def test_failed_undo_keeps_the_earlier_files(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, 'out')
            out.mkdir()
            out.joinpath('a').write_text('old a')
            real = os.replace

            def replace(a, b):
                if Path(a).name == 'b' or Path(a).parent.name == 'old':
                    raise OSError('disk')
                real(a, b)
            with mock.patch.object(ap.os, 'replace', replace), self.assertRaisesRegex(OSError, 'kept in ') as e:
                with ap.staged(out) as new:
                    for name in 'ab':
                        Path(new, name).write_text('new')
            self.assertEqual(Path(str(e.exception).split('kept in ')[1], 'a').read_text(), 'old a')

    def test_links_are_replaced_not_followed(self):
        with tempfile.TemporaryDirectory() as d:
            source, out = Path(d, 'source'), Path(d, 'out')
            source.write_text('source')
            out.mkdir()
            out.joinpath('a').symlink_to(source)
            with ap.staged(out) as new:
                Path(new, 'a').write_text('new')
            self.assertEqual((source.read_text(), tree(out)), ('source', {'a': b'new'}))


@unittest.skipUnless(shutil.which('xdelta3'), 'xdelta3 not installed')
class ApplyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.disc = Disc(folder.name)
        self.disc.make()
        self.before = tree(self.disc.src)
        self.out = Path(folder.name, 'applied')

    def refused(self, reason, out=None, error=ValueError):
        out = out or self.out
        had = tree(out) if out.exists() else None
        with self.assertRaisesRegex(error, reason):
            self.disc.apply(out)
        self.assertEqual(tree(out) if out.exists() else None, had)

    def test_apply_gives_the_full_disc(self):
        self.disc.src.joinpath('notes.txt').write_text('not part of the disc')
        self.disc.apply(self.out)
        self.assertEqual(tree(self.out), {**self.before, self.disc.track: self.disc.product})
        self.assertEqual(len(tree(self.out)), 43)

    def test_output_in_the_source_folder_is_refused(self):
        link, parent = Path(self.disc.root, 'link'), Path(self.disc.root, 'parent')
        link.symlink_to(self.disc.src)
        parent.symlink_to(self.disc.root / 'rom')
        for out in (self.disc.src, link, parent / self.disc.src.name, self.disc.src / 'new', link / 'new' / 'deep'):
            self.refused('inside the source', out)
        self.assertEqual(tree(self.disc.src), self.before)

    def test_missing_or_wrong_companion_is_refused(self):
        cue = self.disc.src / 'Fighters Megamix (USA).cue'
        cue.write_text('other')
        self.refused('mismatch: .*cue')
        cue.unlink()
        self.refused('missing: .*cue')

    def test_other_companion_names_are_refused(self):
        victim, evil = self.disc.root / 'victim', self.disc.root / 'rom' / 'victim'
        victim.write_text('mine')
        evil.write_text('evil')
        meta = self.disc.patch.with_suffix('.json')
        good = json.loads(meta.read_text())
        digest = ap.sha256(evil)
        fewer = dict(list(good['companions'].items())[1:])
        for companions in ({**good['companions'], '../victim': digest}, {**fewer, str(evil): digest}, fewer):
            meta.write_text(json.dumps({**good, 'companions': companions}))
            self.refused('does not list')
        self.assertEqual((victim.read_text(), tree(self.disc.src)), ('mine', self.before))

    def test_failures_keep_the_earlier_result(self):
        copy = shutil.copyfile

        def fail_late(a, b):
            if 'Track 40' in str(a):
                raise OSError('disk')
            copy(a, b)
        for earlier in (False, True):
            if earlier:
                self.disc.apply(self.out)
            with mock.patch.object(ap.shutil, 'copyfile', fail_late):
                self.refused('disk', error=OSError)
            patch = self.disc.patch.read_bytes()
            self.disc.patch.write_bytes(patch[:-20])                    # xdelta3 stops with an error
            self.refused('xdelta3', error=subprocess.CalledProcessError)
            self.disc.patch.write_bytes(patch)
            meta = self.disc.patch.with_suffix('.json')
            text = meta.read_text()
            meta.write_text(text.replace(self.disc.manifest['result_sha256'], '0' * 64))
            self.refused('result sha256')
            meta.write_text(text)
        self.assertEqual(tree(self.disc.src), self.before)


@unittest.skipUnless(shutil.which('xdelta3'), 'xdelta3 not installed')
class MakePatchTests(unittest.TestCase):
    def test_failures_keep_the_earlier_patch(self):
        with tempfile.TemporaryDirectory() as d:
            disc = Disc(d)
            folder = disc.patch.parent
            faults = [mock.patch.object(mp.vcdiff, 'encode', side_effect=ValueError('fault')),
                      mock.patch.object(mp, 'check_payload', side_effect=ValueError('fault')),
                      mock.patch.object(mp.json, 'dump', side_effect=ValueError('fault'))]
            for earlier in (False, True):
                if earlier:
                    disc.make()
                    self.assertEqual(sorted(tree(folder)), ['p.json', 'p.xdelta'])
                had = tree(folder) if earlier else None
                for fault in faults:
                    with fault, self.assertRaisesRegex(ValueError, 'fault'):
                        disc.make()
                    self.assertEqual(tree(folder) if folder.exists() else None, had)


if __name__ == '__main__':
    unittest.main()
