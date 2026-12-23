"""build.py Expected Write checks on synthetic data (no game data).
Run: python -m unittest discover -s tests"""
import hashlib
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location('build', Path(__file__).parents[1] / 'build.py')
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
sys.path.insert(0, str(Path(__file__).parent))
import test_disc  # noqa: E402
from test_patch import Disc, tree  # noqa: E402


def write(file, offset, data, src, writer='t'):
    return {'writer': writer, 'file': file, 'offset': offset, 'data': data,
            'expect_sha256': hashlib.sha256(src[offset:offset + len(data)]).hexdigest()}


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.files = {'A.DAT': bytes(range(256)) * 20, 'B.DAT': b'\x11' * 100}

    def test_empty_plan_changes_nothing(self):
        self.assertEqual(build.plan_and_apply([], self.files), ({}, []))

    def test_apply_registered_write(self):
        new, ranges = build.plan_and_apply([write('A.DAT', 0xA8, b'\xff' * 4, self.files['A.DAT'])], self.files)
        self.assertEqual(new['A.DAT'][0xA8:0xAC], b'\xff' * 4)
        self.assertEqual(ranges, [('t', 'A.DAT', 0xA8, 0xAC)])

    def test_overlap_fails(self):
        a = self.files['A.DAT']
        with self.assertRaisesRegex(ValueError, 'overlap'):
            build.plan_and_apply([write('A.DAT', 10, b'xx', a, 'w1'), write('A.DAT', 11, b'yy', a, 'w2')], self.files)

    def test_write_into_extra_options_code_fails(self):
        exe = bytes(0x40000)
        for offset in (0x3275E, 0x33587, 0x1C9CC):
            with self.assertRaisesRegex(ValueError, 'protected'):
                build.plan_and_apply([write('1ST_READ.DAT', offset, b'x', exe)], {'1ST_READ.DAT': exe})
        build.plan_and_apply([write('1ST_READ.DAT', 0x33588, b'x', exe)], {'1ST_READ.DAT': exe})

    def test_adjacent_writes_pass(self):
        a = self.files['A.DAT']
        new, _ = build.plan_and_apply([write('A.DAT', 10, b'xx', a), write('A.DAT', 12, b'yy', a)], self.files)
        self.assertEqual(new['A.DAT'][10:14], b'xxyy')

    def test_expectation_mismatch_fails(self):
        w = write('A.DAT', 10, b'xx', self.files['A.DAT'])
        w['expect_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'expectation mismatch'):
            build.plan_and_apply([w], self.files)

    def test_out_of_file_write_fails(self):
        w = write('B.DAT', 99, b'xx', self.files['B.DAT'] + b'\0')
        with self.assertRaisesRegex(ValueError, 'outside source'):
            build.plan_and_apply([w], self.files)

    def test_unregistered_diff_detected(self):
        old = self.files['A.DAT']
        new = bytearray(old)
        new[10:12] = b'xx'
        new[500] ^= 1
        self.assertIsNone(build.unregistered(old, bytes(new[:500]) + old[500:], [(10, 12)]))
        self.assertEqual(build.unregistered(old, bytes(new), [(10, 12)]), 500)

    def test_track_ranges_split_at_sector_boundary(self):
        entries = [('A.DAT', 20, 5120, False, None)]
        tr = build.track_ranges(entries, [('t', 'A.DAT', 2046, 2050)])
        self.assertEqual(tr, [[20 * 2352 + 16 + 2046, 20 * 2352 + 16 + 2048],
                              [21 * 2352 + 16, 21 * 2352 + 18]])

    def test_fmm_write_without_pointer_data_fails(self):
        saved = build.POINTERS
        build.POINTERS = '/nonexistent/fmm_pointers.csv'
        try:
            w = {'writer': 't', 'file': 'FMM:341:9124', 'offset': 0, 'data': b'x', 'expect_sha256': ''}
            with self.assertRaisesRegex(ValueError, 'FMM change requested but .*missing'):
                build.plan_and_apply([w], self.files)
        finally:
            build.POINTERS = saved


    def test_fmm_move_flag_relocates_stream(self):
        import struct
        import tempfile
        raw = b'menu' * 100
        packed = build.archive.gzip_bytes(raw)
        exe = bytearray(build.archive.TABLE + build.archive.COUNT * 4)
        struct.pack_into('>HH', exe, build.archive.TABLE + 4 * 342, 1, 0)
        for i in range(343, build.archive.COUNT):
            struct.pack_into('>HH', exe, build.archive.TABLE + 4 * i, 0, 1)
        struct.pack_into('>I', exe, 0x100, 0x05C63000 + 64)
        arc = bytearray(2048)
        arc[64:64 + len(packed)] = packed
        files = {'1ST_READ.DAT': bytes(exe), 'FMM_DATA.DAT': bytes(arc)}
        saved = build.POINTERS
        with tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False) as f:
            f.write('chunk,stream_offset,ptr_file,ptr_offset,ptr_kind,status\n'
                    '342,64,1ST_READ.DAT,0x100,abs_vdp1,confirmed\n')
        build.POINTERS = f.name
        try:
            w = write('FMM:342:64', 0, raw[:4], raw)
            new, _ = build.plan_and_apply([w], files)
            self.assertEqual(new['1ST_READ.DAT'], files['1ST_READ.DAT'])  # fits its slot: in place
            new, ranges = build.plan_and_apply([dict(w, move=True)], files)
            off = struct.unpack_from('>I', new['1ST_READ.DAT'], 0x100)[0] - 0x05C63000
            self.assertNotEqual(off, 64)
            self.assertEqual(off % 2, 0)
            self.assertTrue(all(0x100 <= a < b <= 0x104 for _, f, a, b in ranges if f == '1ST_READ.DAT'))
            self.assertEqual(list(build.archive.streams(new['FMM_DATA.DAT']))[0][::2], (off, raw))
        finally:
            build.POINTERS = saved
            Path(f.name).unlink()


class OutputTests(unittest.TestCase):
    """build() on the synthetic disc set of test_patch.py with one component."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.disc, self.root = Disc(folder.name), Path(folder.name)
        self.before = tree(self.disc.src)
        self.component('a5')
        sums = mock.patch.object(build.verify_source, 'SUMS', self.disc.sums)
        sums.start()
        self.addCleanup(sums.stop)

    def component(self, byte):
        folder = self.root / 'patches' / 'c'
        folder.mkdir(parents=True, exist_ok=True)
        expect = hashlib.sha256(test_disc.content('FILE1.DAT', 8)).hexdigest()
        folder.joinpath('writes.toml').write_text(f'[[write]]\nwriter = "c"\nfile = "FILE1.DAT"\noffset = 0\n'
                                                  f'expect_sha256 = "{expect}"\ndata = "{byte * 8}"\n')

    def build(self, out='product', work='work'):
        return build.build(self.root / 'rom', self.root / work, self.root / out, ['c'], self.root / 'patches')

    def test_links_in_the_work_folder_are_not_written_through(self):
        files = self.root / 'work' / 'build' / 'files'
        for link in (os.symlink, os.link):
            files.mkdir(parents=True, exist_ok=True)
            path = files / 'FILE1.DAT'
            path.unlink(missing_ok=True)
            link(self.disc.src / self.disc.track, path)
            self.build()
            self.assertEqual(tree(self.disc.src), self.before)

    def test_build_and_repeat(self):
        disc = self.root / 'product' / 'disc'
        self.disc.src.joinpath('notes.txt').write_text('not part of the disc')
        self.build()
        first = tree(disc)
        self.assertEqual(first[self.disc.track], self.disc.product)
        self.assertEqual(first.keys(), self.before.keys() | {'build.json'})
        self.build()                                            # over its own links to the source
        self.assertEqual(tree(disc), first)

    def test_outputs_in_the_source_folder_are_refused(self):
        self.root.joinpath('linked').mkdir()
        self.root.joinpath('linked', 'disc').symlink_to(self.disc.src)
        self.root.joinpath('worklink').mkdir()
        self.root.joinpath('worklink', 'build').symlink_to(self.disc.src)
        source = os.path.join('rom', self.disc.src.name)
        for args in ({'out': 'linked'}, {'out': source}, {'work': 'worklink'}, {'work': source}):
            with self.assertRaisesRegex(ValueError, 'inside the source'):
                self.build(**args)
        self.assertEqual(tree(self.disc.src), self.before)

    def test_failures_keep_the_earlier_result(self):
        disc = self.root / 'product' / 'disc'
        faults = [mock.patch.object(build, 'rebuild', side_effect=OSError('fault')),
                  mock.patch.object(build, 'track_ranges', return_value=[]),        # -> unregistered sector change
                  mock.patch.object(build.shutil, 'copyfile', side_effect=OSError('fault')),
                  mock.patch.object(build.os, 'symlink', side_effect=OSError('fault')),
                  mock.patch.object(build.json, 'dump', side_effect=OSError('fault'))]
        for earlier in (False, True):
            if earlier:
                self.component('a5')
                self.build()
                self.component('5a')                            # the next build would differ
            had = tree(disc) if earlier else None
            for fault in faults:
                with fault, self.assertRaisesRegex((OSError, ValueError), 'fault|unregistered'):
                    self.build()
                self.assertEqual(tree(disc) if disc.exists() else None, had)
        self.assertEqual(tree(self.disc.src), self.before)


if __name__ == '__main__':
    unittest.main()
