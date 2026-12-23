import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest


spec = importlib.util.spec_from_file_location('archive', Path(__file__).parents[1] / 'tools/fmm/archive.py')
archive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(archive)


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.raw = b'hello' * 100
        self.packed = archive.gzip_bytes(self.raw)
        self.offset = 128
        self.exe = bytearray(0x100)
        struct.pack_into('>HH', self.exe, 0x80, 1, 0)
        struct.pack_into('>I', self.exe, 0x20, archive.POINTER_BASE + self.offset)
        self.data = bytearray(2048)
        self.data[self.offset:self.offset + len(self.packed)] = self.packed
        self.row = dict(chunk='0', stream_offset=str(self.offset), ptr_file='1ST_READ.DAT',
                        ptr_offset='0x20', ptr_kind='abs_lwram', status='confirmed')

    def run_replace(self, raw, rows=None, limits=None, force_move=False):
        return archive.replace(bytes(self.exe), bytes(self.data), 0, self.offset, raw,
                               [self.row] if rows is None else rows, limits, force_move, 1, 0x80)

    def test_unchanged_roundtrip_and_in_place(self):
        self.assertEqual(archive.chunks(self.exe, self.data, 1, 0x80), [(0, 2048)])
        self.assertEqual(list(archive.streams(self.data)), [(self.offset, len(self.packed), self.raw)])
        exe, data, off = self.run_replace(self.raw)
        self.assertEqual(exe, bytes(self.exe))
        self.assertEqual(off, self.offset)
        self.assertEqual(list(archive.streams(data))[0][2], self.raw)

    def test_move_updates_pointer(self):
        exe, data, off = self.run_replace(self.raw, force_move=True)
        self.assertGreater(off, self.offset)
        self.assertEqual(struct.unpack_from('>I', exe, 0x20)[0], archive.POINTER_BASE + off)
        self.assertEqual(list(archive.streams(data)), [(off, len(self.packed), self.raw)])

    def test_internal_chunk_pointer(self):
        struct.pack_into('>I', self.data, 0x40, archive.POINTER_BASE + self.offset)
        row = dict(self.row, ptr_file='FMM_DATA.DAT', ptr_offset='0x40')
        exe, data, off = self.run_replace(self.raw, rows=[row], force_move=True)
        self.assertEqual(exe, bytes(self.exe))
        self.assertEqual(struct.unpack_from('>I', data, 0x40)[0], archive.POINTER_BASE + off)
        self.assertEqual(list(archive.streams(data))[0][2], self.raw)

    def test_unresolved_pointer_and_wrong_expected_value_rejected(self):
        for rows in ([], [dict(self.row, status='unresolved')]):
            with self.assertRaisesRegex(ValueError, 'pointer unresolved'):
                self.run_replace(self.raw, rows=rows, force_move=True)
        self.exe[0x23] ^= 1
        with self.assertRaisesRegex(ValueError, 'pointer expected'):
            self.run_replace(self.raw, force_move=True)

    def test_no_room_and_growth_limit_rejected(self):
        self.data[1024:] = b'X' * 1024
        with self.assertRaisesRegex(ValueError, 'no room'):
            self.run_replace(self.raw, force_move=True)
        with self.assertRaisesRegex(ValueError, 'consumer limits missing'):
            self.run_replace(self.raw + b'new bytes')

    def test_unresolved_and_exceeded_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'limits.toml'
            path.write_text('[[consumer]]\nchunks=[0]\nstatus="unresolved"\n')
            with self.assertRaisesRegex(ValueError, 'unresolved'):
                self.run_replace(self.raw + b'new bytes', limits=path)
            path.write_text('[[consumer]]\nchunks=[0]\nstatus="confirmed"\n'
                            'max_compressed=9999\nmax_decompressed=1\nmax_upload=9999\n')
            with self.assertRaisesRegex(ValueError, 'max_decompressed'):
                self.run_replace(self.raw + b'new bytes', limits=path)


if __name__ == '__main__':
    unittest.main()
