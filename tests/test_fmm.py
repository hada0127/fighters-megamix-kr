import importlib.util
import random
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


    def test_stream_align_from_limits(self):
        self.data[1000:1001] = b'X'  # tail 1001 -> next start honours stream_align
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'limits.toml'
            for align, want in ((1, 1001), (2, 1002), (4, 1004)):
                path.write_text(f'[[consumer]]\nchunks=[0]\nstatus="confirmed"\nstream_align={align}\n')
                _, _, off = self.run_replace(self.raw, limits=path, force_move=True)
                self.assertEqual(off, want)

    def test_compressed_growth_needs_confirmed_max_compressed(self):
        grown = bytes(range(256)) * 3  # larger gzip member and larger raw
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'limits.toml'
            path.write_text('[[consumer]]\nchunks=[0]\nstatus="confirmed"\nmax_compressed=2048\n'
                            '[[consumer]]\nchunks=[0]\nstatus="unresolved"\nmax_compressed=0\n')
            # raw also grows, so the unresolved consumer forbids it
            with self.assertRaisesRegex(ValueError, 'decompressed growth forbidden'):
                self.run_replace(grown, limits=path)
            path.write_text('[[consumer]]\nchunks=[0]\nstatus="confirmed"\nmax_compressed=1024\n')
            with self.assertRaisesRegex(ValueError, 'max_compressed exceeded'):
                self.run_replace(grown, limits=path)
            path.write_text('[[consumer]]\nchunks=[0]\nstatus="confirmed"\nmax_compressed=0\n')
            with self.assertRaisesRegex(ValueError, 'consumer limit unresolved'):
                self.run_replace(grown, limits=path)

    def test_compressed_growth_allowed_beside_unresolved_inflate(self):
        noise = random.Random(2).randbytes(len(self.raw))  # same raw size, larger gzip member
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'limits.toml'
            path.write_text('[[consumer]]\nchunks=[0]\nstatus="confirmed"\nmax_compressed=2048\n'
                            'stream_align=2\n'
                            '[[consumer]]\nchunks=[0]\nstatus="unresolved"\nmax_compressed=0\n')
            exe, data, off = self.run_replace(noise, limits=path)
            self.assertEqual(struct.unpack_from('>I', exe, 0x20)[0], archive.POINTER_BASE + off)
            self.assertEqual(dict((p, r) for p, _, r in archive.streams(data))[off], noise)

    def test_decompressed_growth_within_confirmed_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'limits.toml'
            path.write_text('[[consumer]]\nchunks=[0]\nstatus="confirmed"\nmax_compressed=2048\n'
                            'max_decompressed=600\nmax_upload=600\n')
            _, data, off = self.run_replace(self.raw + b'grow', limits=path)
            self.assertEqual(dict((p, r) for p, _, r in archive.streams(data))[off], self.raw + b'grow')
            path.write_text('[[consumer]]\nchunks=[0]\nstatus="confirmed"\nmax_compressed=2048\n'
                            'max_decompressed=0\nmax_upload=600\n')
            with self.assertRaisesRegex(ValueError, 'max_decompressed exceeded'):
                self.run_replace(self.raw + b'grow', limits=path)


class AbsVdp1Tests(unittest.TestCase):
    def test_vdp1_pointer_updated(self):
        raw = b'vdp1' * 200
        packed = archive.gzip_bytes(raw)
        exe = bytearray(0x100)
        struct.pack_into('>HH', exe, 0x80, 1, 0)
        struct.pack_into('>I', exe, 0x20, 0x05C63000 + 64)
        data = bytearray(2048)
        data[64:64 + len(packed)] = packed
        row = dict(chunk='0', stream_offset='64', ptr_file='1ST_READ.DAT', ptr_offset='0x20',
                   ptr_kind='abs_vdp1', status='confirmed')
        new_exe, new_data, off = archive.replace(bytes(exe), bytes(data), 0, 64, raw, [row], None,
                                                 True, 1, 0x80)
        self.assertEqual(off % 2, 0)
        self.assertNotEqual(off, 64)
        self.assertEqual(struct.unpack_from('>I', new_exe, 0x20)[0], 0x05C63000 + off)
        self.assertEqual(list(archive.streams(new_data)), [(off, len(packed), raw)])
        # an LWRAM-based value at the same place is a mismatch for abs_vdp1
        struct.pack_into('>I', exe, 0x20, archive.POINTER_BASE + 64)
        with self.assertRaisesRegex(ValueError, 'pointer expected'):
            archive.replace(bytes(exe), bytes(data), 0, 64, raw, [row], None, True, 1, 0x80)


class ChunkTableTests(unittest.TestCase):
    def setUp(self):
        self.raw = bytes(range(256)) * 2
        self.packed = archive.gzip_bytes(self.raw)
        self.exe = bytearray(0x100)
        struct.pack_into('>HH', self.exe, 0x80, 1, 0)
        self.data = bytearray(2048)
        self.data[:len(self.packed)] = self.packed
        self.row = dict(chunk='0', stream_offset='0', ptr_file='1ST_READ.DAT', ptr_offset='0x80',
                        ptr_kind='chunk_table', status='confirmed')
        self.limits = Path(tempfile.mkdtemp()) / 'limits.toml'
        self.limits.write_text('[[consumer]]\nchunks=[0]\nstatus="confirmed"\nmax_compressed=2048\n'
                               'max_decompressed=4096\nmax_upload=4096\n')

    def run_replace(self, raw, force_move=False):
        return archive.replace(bytes(self.exe), bytes(self.data), 0, 0, raw, [self.row],
                               self.limits, force_move, 1, 0x80)

    def test_grows_in_place_into_zero_tail(self):
        grown = self.raw + bytes(range(255, -1, -1)) * 2
        exe, data, off = self.run_replace(grown)
        self.assertEqual((off, exe), (0, bytes(self.exe)))
        self.assertEqual(list(archive.streams(data))[0][2], grown)

    def test_no_move_and_no_overwrite(self):
        with self.assertRaisesRegex(ValueError, 'cannot move'):
            self.run_replace(self.raw, force_move=True)
        self.data[2000] = 1  # live data after the stream
        with self.assertRaisesRegex(ValueError, 'no room for chunk_table'):
            self.run_replace(self.raw + bytes(range(255, -1, -1)) * 2)


class StageSeqTests(unittest.TestCase):
    """Chunk 275 (stage 0) walks u16 fields 13, 16, 10, 15, ... from 1ST_READ.DAT 0x7E1E0."""

    def setUp(self):
        self.a = bytes(range(256)) * 2
        self.b = b'second' * 50
        pa, pb = archive.gzip_bytes(self.a), archive.gzip_bytes(self.b)
        self.palette = b'\x7f' * 33
        hdr = archive.STAGE_HEADER
        self.exe = bytearray(hdr + 56)
        for i in range(275):
            struct.pack_into('>HH', self.exe, 0x100 + 4 * i, 0, 0)
        struct.pack_into('>HH', self.exe, 0x100 + 4 * 275, 1, 0)
        struct.pack_into('>H', self.exe, hdr + 2 * 13, len(pa))
        struct.pack_into('>H', self.exe, hdr + 2 * 16, len(pb))
        struct.pack_into('>H', self.exe, hdr + 2 * 10, len(self.palette))
        self.data = bytearray(b'\xee' * 2048)  # bytes past the walk are not zero
        body = pa + pb + self.palette
        self.data[:len(body)] = body
        self.end = len(body)
        self.offsets = (0, len(pa))
        self.rows = [dict(chunk='275', stream_offset=str(self.offsets[0]), ptr_file='1ST_READ.DAT',
                          ptr_offset=hex(hdr + 26), ptr_kind='stage_seq_u16', status='confirmed'),
                     dict(chunk='275', stream_offset=str(self.offsets[1]), ptr_file='1ST_READ.DAT',
                          ptr_offset=hex(hdr + 32), ptr_kind='stage_seq_u16', status='confirmed')]
        self.limits = Path(tempfile.mkdtemp()) / 'limits.toml'
        self.limits.write_text('[[consumer]]\nchunks=[275]\nstatus="confirmed"\nmax_compressed=2048\n'
                               'max_decompressed=0\nmax_upload=0\nstream_align=1\n')

    def run_replace(self, offset, raw, force_move=False, limits=True):
        return archive.replace(bytes(self.exe), bytes(self.data), 275, offset, raw, self.rows,
                               self.limits if limits else None, force_move, 276, 0x100)

    def walk(self, exe, data):
        hdr, pos, out = archive.STAGE_HEADER, 0, []
        for i in archive.STAGE_ORDER:
            n = struct.unpack_from('>H', exe, hdr + 2 * i)[0]
            out.append(data[pos:pos + n])
            pos += n
        return out, pos

    def test_shrink_shifts_following_and_zeroes_end(self):
        exe, data, off = self.run_replace(0, self.a, force_move=True)
        self.assertEqual(off, 0)
        (a, b, pal, *_), end = self.walk(exe, data)
        self.assertEqual(archive.gzip_bytes(self.a), a)
        self.assertEqual(list(archive.streams(b))[0][2], self.b)
        self.assertEqual(pal, self.palette)
        self.assertEqual(end, self.end)  # same content, same zlib output: no delta
        exe2, data2, _ = archive.replace(exe, data, 275, 0, self.a[:256], self.rows, self.limits,
                                         True, 276, 0x100)
        (a2, b2, pal2, *_), end2 = self.walk(exe2, data2)
        self.assertLess(end2, self.end)
        self.assertEqual((list(archive.streams(b2))[0][2], pal2), (self.b, self.palette))
        self.assertEqual(data2[end2:self.end], b'\0' * (self.end - end2))
        self.assertEqual(data2[self.end:], data[self.end:])

    def test_growth_shifts_into_unwalked_bytes(self):
        grown = bytes(range(256)) + bytes(range(255, -1, -1))  # same raw size, larger gzip
        self.assertGreater(len(archive.gzip_bytes(grown)), self.offsets[1])
        exe, data, _ = self.run_replace(0, grown)
        (a, b, pal, *_), end = self.walk(exe, data)
        self.assertEqual(list(archive.streams(a))[0][2], grown)
        self.assertEqual((list(archive.streams(b))[0][2], pal), (self.b, self.palette))
        self.assertGreater(end, self.end)
        self.assertEqual(data[end:], bytes(self.data[end:]))

    def test_second_stream_and_mismatch(self):
        exe, data, off = self.run_replace(self.offsets[1], self.b, force_move=True)
        self.assertEqual(off, self.offsets[1])
        self.assertEqual(self.walk(exe, data)[0][2], self.palette)
        bad = dict(self.rows[1], ptr_offset=hex(archive.STAGE_HEADER + 2))  # field 1 is not walked
        with self.assertRaisesRegex(ValueError, 'not walked'):
            archive.replace(bytes(self.exe), bytes(self.data), 275, self.offsets[1], self.b,
                            [self.rows[0], bad], None, True, 276, 0x100)
        struct.pack_into('>H', self.exe, archive.STAGE_HEADER + 26, 5)  # sum no longer matches
        with self.assertRaisesRegex(ValueError, 'pointer expected'):
            self.run_replace(self.offsets[1], self.b, force_move=True)

    def test_no_room(self):
        noise = random.Random(1).randbytes(2100)  # gzip larger than the whole chunk
        self.limits.write_text('[[consumer]]\nchunks=[275]\nstatus="confirmed"\nmax_compressed=2048\n'
                               'max_decompressed=4096\nmax_upload=4096\n')
        with self.assertRaisesRegex(ValueError, 'no room for stage'):
            self.run_replace(0, noise)

if __name__ == '__main__':
    unittest.main()
