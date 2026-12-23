"""tools/disc tests on a synthetic MODE1/2352 ISO9660 track (no game data).
Run: python -m unittest discover -s tests   (or python -m pytest tests)"""
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools', 'disc'))
import discfs  # noqa: E402
import rebuild  # noqa: E402
import verify_source  # noqa: E402

SEC, USR = discfs.SEC, discfs.USR
TOTAL = 26
FILES = {'FILE1.DAT': (20, 3000), 'FILE2.DAT': (23, 100)}


def record(name, lba, size, is_dir=False):
    ln = 33 + len(name)
    ln += ln & 1
    r = bytearray(ln)
    r[0] = ln
    struct.pack_into('<I', r, 2, lba)
    struct.pack_into('>I', r, 6, lba)
    struct.pack_into('<I', r, 10, size)
    struct.pack_into('>I', r, 14, size)
    r[25] = 2 if is_dir else 0
    r[32] = len(name)
    r[33:33 + len(name)] = name
    return bytes(r)


def content(name, size):
    return bytes((i * 7 + len(name) + ord(name[4])) & 0xFF for i in range(size))


def raw_sector(lba, user):
    m, s, f = (lba + 150) // 4500, (lba + 150) // 75 % 60, (lba + 150) % 75
    bcd = lambda v: (v // 10) << 4 | v % 10  # noqa: E731
    head = b'\x00' + b'\xff' * 10 + b'\x00' + bytes([bcd(m), bcd(s), bcd(f), 1])
    return head + user + bytes(SEC - 16 - USR)


def build_track():
    users = [bytes(USR)] * TOTAL
    pvd = bytearray(USR)
    pvd[0:6] = b'\x01CD001'
    pvd[156:190] = record(b'\x00', 18, USR, True)
    users[16] = bytes(pvd)
    d = record(b'\x00', 18, USR, True) + record(b'\x01', 18, USR, True)
    for name, (lba, size) in FILES.items():
        d += record(name.encode() + b';1', lba, size)
    users[18] = d + bytes(USR - len(d))
    for name, (lba, size) in FILES.items():
        n = (size + USR - 1) // USR
        data = content(name, size) + bytes(n * USR - size)
        for i in range(n):
            users[lba + i] = data[i * USR:(i + 1) * USR]
    return b''.join(rebuild.encode(raw_sector(i, u)) for i, u in enumerate(users))


def edc_bitwise(data):
    crc = 0
    for v in data:
        crc ^= v
        for _ in range(8):
            crc = (crc >> 1) ^ (0xD8018001 if crc & 1 else 0)
    return crc


class DiscTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.track = os.path.join(self.d, 'track.bin')
        self.img = build_track()
        with open(self.track, 'wb') as f:
            f.write(self.img)
        self.files = os.path.join(self.d, 'files')
        discfs.extract(self.track, self.files)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, data):
        with open(os.path.join(self.files, name), 'wb') as f:
            f.write(data)

    def run_rebuild(self):
        out = os.path.join(self.d, 'out', 'track.bin')
        changed = rebuild.rebuild(self.track, self.files, out)
        with open(out, 'rb') as f:
            return changed, f.read()

    def test_edc_matches_bitwise_crc(self):
        s = self.img[20 * SEC:21 * SEC]
        self.assertEqual(struct.unpack_from('<I', s, 2064)[0], edc_bitwise(s[:2064]))

    def test_encode_idempotent_and_verify_clean(self):
        s = self.img[20 * SEC:21 * SEC]
        self.assertEqual(rebuild.encode(s), s)
        self.assertEqual(rebuild.verify(self.img), [])

    def test_verify_reports_corrupt_sector(self):
        bad = bytearray(self.img)
        bad[21 * SEC + 100] ^= 1
        self.assertEqual(rebuild.verify(bytes(bad)), [21])

    def test_listing_and_extract(self):
        with open(self.track, 'rb') as f:
            ents = [(e[0], e[1], e[2]) for e in discfs.listing(f) if not e[3]]
        self.assertEqual(ents, [(n, lba, size) for n, (lba, size) in FILES.items()])
        for name, (_, size) in FILES.items():
            with open(os.path.join(self.files, name), 'rb') as f:
                self.assertEqual(f.read(), content(name, size))

    def test_unchanged_rebuild_is_identical(self):
        changed, out = self.run_rebuild()
        self.assertEqual(changed, [])
        self.assertEqual(out, self.img)

    def test_same_size_change_touches_only_file_sectors(self):
        new = bytearray(content('FILE1.DAT', 3000))
        new[2500] ^= 0xFF
        self.put('FILE1.DAT', bytes(new))
        changed, out = self.run_rebuild()
        self.assertEqual(changed, ['FILE1.DAT'])
        diff = [i for i in range(TOTAL) if out[i * SEC:(i + 1) * SEC] != self.img[i * SEC:(i + 1) * SEC]]
        self.assertEqual(diff, [21])
        self.assertEqual(rebuild.verify(out), [])

    def test_grow_within_allocation_updates_directory(self):
        self.put('FILE2.DAT', bytes(range(256)) * 20)  # 5120 bytes, 3 sectors allocated
        _, out = self.run_rebuild()
        self.assertEqual(rebuild.verify(out), [])
        with open(os.path.join(self.d, 'out', 'track.bin'), 'rb') as f:
            sizes = {e[0]: e[2] for e in discfs.listing(f)}
        self.assertEqual(sizes['FILE2.DAT'], 5120)

    def test_grow_past_allocation_fails(self):
        self.put('FILE1.DAT', bytes(3 * USR + 1))  # FILE1 owns LBA 20-22
        with self.assertRaises(ValueError):
            self.run_rebuild()


class VerifySourceTest(unittest.TestCase):
    def test_check(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'a.bin'), 'wb') as f:
                f.write(b'abc')
            good = [[verify_source.sha256(os.path.join(d, 'a.bin')), 'a.bin']]
            self.assertIsNone(verify_source.check(d, good))
            self.assertEqual(verify_source.check(d, [['0' * 64, 'a.bin']]), 'sha256 mismatch: a.bin')
            self.assertEqual(verify_source.check(d, good + [['0' * 64, 'b.bin']]), 'missing: b.bin')


class SourceTrackTests(unittest.TestCase):
    def test_rebuild_never_writes_the_source_track(self):
        with tempfile.TemporaryDirectory() as d:
            src, link, files = (os.path.join(d, n) for n in ('src.bin', 'link.bin', 'files'))
            with open(src, 'wb') as f:
                f.write(build_track())
            os.symlink(src, link)
            discfs.extract(src, files)
            for out in (src, link):
                with self.assertRaisesRegex(ValueError, 'is the source track'):
                    rebuild.rebuild(src, files, out)
            with open(src, 'rb') as f:
                self.assertEqual(f.read(), build_track())


if __name__ == '__main__':
    unittest.main()
