"""build.py Expected Write checks on synthetic data (no game data).
Run: python -m unittest discover -s tests"""
import hashlib
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('build', Path(__file__).parents[1] / 'build.py')
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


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


if __name__ == '__main__':
    unittest.main()
