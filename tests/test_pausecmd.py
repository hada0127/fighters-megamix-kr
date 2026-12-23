"""tools/pausecmd list blocks and cave without game data (synthetic icon chunk, synthetic free space)."""
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/pausecmd'))
import check32  # noqa: E402
import lists  # noqa: E402
import mkwrites  # noqa: E402

FIELDS = 'move_id,source_name,ko_name,input,condition,condition_ko,source,state'.split(',')
SLUGS = [lists.slug(n) for n in lists.movelist.FIGHTERS]


def icons():
    """Icon chunk whose 9 cells per token all point at one cell of colour 2 (white fill)."""
    data = bytearray(lists.ICON_MAPS + 18 * 0x20)
    data[lists.ICON_TILES:lists.ICON_TILES + 32] = b'\x22' * 32
    return bytes(data)


def row(name, tokens, condition=''):
    return dict.fromkeys(FIELDS, '') | {'ko_name': name, 'input': tokens, 'condition_ko': condition}


def csv_of(slug):
    game = ROOT / 'text/movelist' / f'{slug}.csv'
    return game if game.exists() else ROOT / 'text/movelist/external' / f'{slug}.csv'


class Block(unittest.TestCase):
    def test_layout(self):
        rows = [row('가나', '72')] * 10 + [row('다라', '6a 71 72', '근접')] * 3
        block = lists.block(3, '반', rows, [list(range(13)), [0, 1]], icons())
        char, two_plane, slices, pool, pages, table, pages2, table2 = struct.unpack_from('>8H', block)
        self.assertEqual((char, pages, pages2), (3, 2, 1))
        self.assertEqual(table2 - table, 2 * 2 * lists.LINES)
        texts = (len(block) - pool - 16 * two_plane) // 32
        self.assertEqual(slices, -(-(two_plane + 4 * texts) // lists.SLICE))

    def test_every_line_is_88_columns(self):
        block = lists.block(0, '반', [row('가', '61 71 72 ' * 9, '근접')], [[0], [0]], icons())
        for at in struct.unpack_from(f'>{lists.LINES}H', block, struct.unpack_from('>H', block, 10)[0]):
            columns = 0
            while columns < lists.COLS:
                at += 2
                code = struct.unpack_from('>H', block, at)[0]
                columns += code if code < 0x1000 else 2 if code < 0x8000 else 3
            self.assertEqual(columns, lists.COLS)

    def test_long_input_goes_to_its_own_line_and_is_not_split(self):
        glyphs = lists.Glyphs(icons())
        short, long = lists.move_lines([row('가', '72'), row('나', '65 ' * 27, '근접')], glyphs)
        self.assertEqual((len(short), len(long)), (1, 2))
        pages = lists.paginate([short] * 10 + [long])
        self.assertEqual([len(p) for p in pages], [10, 2])

    def test_too_many_characters_fail(self):
        rows = [row(chr(0xAC00 + 28 * i), '72') for i in range(399)]
        with self.assertRaises((ValueError, lists.styled.RenderError)):
            lists.block(0, '반', rows, [list(range(399))] * 2, icons())

    def test_drawing_shows_the_ruled_line(self):
        img = check32.draw(lists.block(0, '반', [row('가', '72')], [[0], [0]], icons()), 0, 0)
        self.assertEqual(img.size, (704, 448))
        self.assertEqual(img.getpixel((700, 16 + 32)), (0, 0, 0))


class Csv(unittest.TestCase):
    def test_every_character_fits(self):
        names = lists.korean_names()
        for char, slug in enumerate(SLUGS):
            rows = lists.read_rows(csv_of(slug))
            self.assertTrue(rows, slug)
            block = lists.block(char, names[slug], rows, [list(range(len(rows)))] * 2, icons())
            self.assertLessEqual(len(block), mkwrites.SLOT_BYTES)

    def test_external_rows(self):
        files = sorted((ROOT / 'text/movelist/external').glob('*.csv'))
        self.assertEqual(len(files), 10)
        for path in files:
            for i, r in enumerate(lists.read_rows(path)):
                self.assertEqual(list(r), FIELDS)
                self.assertEqual(r['move_id'], f'{path.stem}-{i:03d}')
                self.assertTrue(r['ko_name'] and r['source'], r['move_id'])
                self.assertIn(r['state'], ('verified', 'unverified'), r['move_id'])
                self.assertEqual(bool(r['condition']), bool(r['condition_ko']), r['move_id'])
                self.assertTrue(all(0x61 <= t <= 0x77 for t in bytes.fromhex(r['input'])), r['move_id'])


class Writes(unittest.TestCase):
    def test_code_fits_and_holds_the_tables(self):
        table = bytes(range(128))
        resident, body, labels = mkwrites.code(table, b'\x00\x01\x23\x45')
        self.assertLessEqual(len(resident), mkwrites.CAVE_SIZE)
        self.assertLessEqual(len(body), mkwrites.SECTOR)
        self.assertEqual(body[-128:], table)
        self.assertEqual(resident[labels['L_bodyblock'] - mkwrites.CAVE:][:4], b'\x00\x01\x23\x45')
        self.assertTrue(all(mkwrites.CAVE <= labels[name] < mkwrites.CAVE + len(resident) for _, _, name in mkwrites.HOOKS))

    def test_place_never_overlaps(self):
        blocks = [bytes(n * 2048 - 5) for n in (3, 1, 2, 2)]
        spots = mkwrites.place(blocks, [[100, 5], [200, 3]])
        used = [s for first, n in spots for s in range(first, first + n)]
        self.assertEqual([n for _, n in spots], [3, 1, 2, 2])
        self.assertEqual(len(used), len(set(used)))
        with self.assertRaises(ValueError):
            mkwrites.place(blocks, [[100, 2]])


if __name__ == '__main__':
    unittest.main()
