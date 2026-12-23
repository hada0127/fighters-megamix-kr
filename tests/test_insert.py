"""tools/text/insert.py and blocks.py on a synthetic executable + chunk (no game data)."""
import os
import struct
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'tools', 'text'))
import blocks  # noqa: E402
import insert  # noqa: E402
import qa_screens  # noqa: E402
from blocks import archive, vdp2  # noqa: E402

ROW = {'block_id': 'G-1-0', 'map': '1:0', 'source_text': 'AB', 'ko': '가', 'style': 'records_item', 'zoom': '1'}


def grid(w, h, value=0):
    return [[value] * (w * 8) for _ in range(h * 8)]


def fake_block(gz=True):
    """(block, exe, chunk): descriptor at exe 0x20, map list at 0x10, two maps of 4x2 cells sharing 3 cels."""
    cels = vdp2.encode_cells([[0] * 64, [1] * 64, [2] * 64], 4)
    maps = [struct.pack('>2H8H', 4, 2, 0, 1, 1, 0, 0, 0, 0, 0), struct.pack('>2H8H', 4, 2, 2, 2, 0, 0, 0, 0, 0, 0)]
    parts = [archive.gzip_bytes(p) if gz else p for p in [cels] + maps]
    offsets = [0, len(parts[0]) + len(parts[0]) % 2]
    offsets.append(offsets[1] + len(parts[1]) + len(parts[1]) % 2)
    chunk = bytearray(offsets[2] + len(parts[2]) + 40)
    for o, p in zip(offsets, parts):
        chunk[o:o + len(p)] = p
    exe = bytearray(0x100)
    struct.pack_into('>2I', exe, 0x10, blocks.LWRAM + offsets[1], blocks.LWRAM + offsets[2])
    struct.pack_into('>4I', exe, 0x20, 2 << 16, len(cels), blocks.EXE_BASE + 0x10, blocks.LWRAM)
    block = blocks.Block('G-1-0', 1, blocks.EXE_BASE + 0x20, bytes(exe), bytes(chunk))
    return block, exe, bytes(chunk), offsets


class BlockTests(unittest.TestCase):
    def test_images(self):
        block, _, _, o = fake_block()
        self.assertEqual(list(block.maps), o[1:])
        image = block.image(o[1])
        self.assertEqual((image[0][:10], image[8][8]), ([0] * 8 + [1, 1], 0))

    def test_source_column(self):
        self.assertEqual(blocks.split_source('341:9124/desc06084604'), (341, 0x06084604))
        self.assertIsNone(blocks.split_source('exe:names'))


class ComposeTests(unittest.TestCase):
    def test_new_text_in_a_map_without_text(self):
        block = types.SimpleNamespace(id='G-1-0', chunk=1, maps={0: None}, image=lambda offset: grid(8, 4))
        image, changed = insert.compose(block, [ROW], {'align': 'right', 'x': 60, 'y': 8})[0]
        dots = {(x, y) for y, row in enumerate(image) for x, v in enumerate(row) if v}
        self.assertTrue(changed)
        self.assertEqual(max(x for x, y in dots if image[y][x] != insert.style('records_item', 1).get('outline')), 59)


    def test_map_without_text_grows_by_repeating_itself(self):
        block = types.SimpleNamespace(id='G-1-0', chunk=1, maps={0: None}, image=lambda offset: [[1, 2] * 4] * 8)
        self.assertEqual(insert.compose(block, [], {})[0], ([[1, 2] * 4] * 8, False))
        self.assertEqual(insert.compose(block, [], {'map': {'1:0': {'size': [2, 3]}}})[0], ([[1, 2] * 8] * 24, True))


class EraseTests(unittest.TestCase):
    def test_row_and_rect(self):
        image = grid(2, 1, 9)
        image[3][5] = 2
        for how in ('row', [[4, 2, 8, 5]]):
            new, removed = insert.erase(image, how)
            self.assertEqual((new, removed), (grid(2, 1, 9), {(5, 3)}))

    def test_pattern_of_the_last_cel(self):
        image = [[(x + y) % 2 for x in range(24)] for y in range(8)]
        expected = [row[:] for row in image]
        image[3][5] = 2
        new, removed = insert.erase(image, 'pattern')
        self.assertEqual((new, removed), (expected, {(5, 3)}))

    def test_artwork_behind_text(self):
        image, sibling, other = grid(1, 1), grid(1, 1), grid(1, 1)
        image[0][:6] = [9, 9, 1, 1, 1, 0]       # text over: known artwork, never seen artwork, nothing
        sibling[0][:6] = [9, 9, 10, 2, 0, 0]
        other[0][:6] = [9, 9, 10, 2, 0, 0]
        new, _ = insert.erase(image, {'art': 9}, [sibling, other])
        self.assertEqual(new[0][:6], [9, 9, 10, 10, 0, 0])

    def test_siblings_disagree(self):
        image = grid(1, 1)
        image[0][0] = 1
        with self.assertRaisesRegex(ValueError, 'different artwork'):
            insert.erase(image, {'art': 9}, [grid(1, 1, 9), grid(1, 1, 10)])


class PlaceTests(unittest.TestCase):
    def test_centre_and_overflow(self):
        image, removed = grid(6, 2), {(10, 3), (37, 12)}
        insert.place(image, removed, ROW, {})
        fill = [x for row in image for x, v in enumerate(row) if 1 <= v <= 7]
        self.assertAlmostEqual((min(fill) + max(fill) + 1) / 2, 24, delta=1)
        with self.assertRaisesRegex(ValueError, 'leaves the 48x16 map'):
            insert.place(grid(6, 2), removed, ROW, {'x': 40, 'align': 'left'})

    def test_two_lines(self):
        image = grid(4, 4)
        insert.place(image, {(0, 0), (31, 31)}, ROW | {'ko': '가\\n나'}, {'pitch': 16})
        self.assertTrue(any(image[8]) and any(image[24]))


class FitTests(unittest.TestCase):
    def test_width_follows_the_text(self):
        opts = insert.fitted(ROW, {'size': 'fit', 'y': 1}, 2)
        self.assertEqual((opts['size'][1], opts['x'] * 2, opts['align']), (2, opts['size'][0] * 8, 'center'))
        self.assertEqual(insert.fitted(ROW, {'size': [3, 1]}, 2), {'size': [3, 1]})


class StoreTests(unittest.TestCase):
    def test_cells_shared_and_palette_kept(self):
        block, _, _, o = fake_block(gz=False)
        block.maps[o[1]].raw = block.maps[o[1]].raw[:4] + b'\x20' + block.maps[o[1]].raw[5:]
        cels, maps = insert.to_cells(block, {m: (block.image(m), False) for m in block.maps})
        self.assertEqual(len(cels) // 32, 3)
        self.assertEqual(struct.unpack_from('>H', maps[o[1]], 4)[0], 0x2000)

    def test_glyph_table_kept(self):
        block, _, chunk, o = fake_block(gz=False)
        table = struct.pack('>3H', 2, 0, 1)
        block.tables = {len(chunk): 0x18}
        block.add_table(chunk + table, len(chunk), 3, 1)
        image = grid(4, 2, 3)
        cels, maps = insert.to_cells(block, {o[1]: (image, True), len(chunk): (block.image(len(chunk)), False)})
        cells = vdp2.decode_cells(cels, 4)
        self.assertEqual([cells[c][0] for c in struct.unpack('>3H', maps[len(chunk)])], [2, 0, 1])

    def test_new_map_and_pointer_list(self):
        block, exe, chunk, o = fake_block(gz=False)
        block.move_list(blocks.EXE_BASE + 0x60, [o[1], 1, o[2]])
        self.assertEqual(block.image(1), block.image(o[1]))
        cels, maps = insert.to_cells(block, {o[1]: (block.image(o[1]), False), 1: (grid(4, 2, 1), True),
                                             o[2]: (grid(4, 2, 2), True)})
        chunk += bytes(64)
        block.maps[o[2]].size += 40                                     # room for the new map
        disc = types.SimpleNamespace(exe=bytes(exe), chunk=lambda n: chunk, spans={1: (0, len(chunk))})
        with mock.patch.object(insert, 'check_stream'):
            out, _ = insert.store(disc, 1, [(block, cels, maps)])
        exe, new = bytearray(exe), bytearray(chunk)
        for w in out:
            (exe if w['file'] == blocks.EXE else new)[w['offset']:w['offset'] + len(w['data'])] = w['data']
        for i, offset in enumerate([o[1], 1, o[2]]):                    # each pointer of the new list, moved or not
            at = blocks.u32(exe, 0x60 + 4 * i) - blocks.LWRAM
            self.assertEqual(bytes(new[at:at + len(maps[offset])]), maps[offset])
        self.assertEqual(exe[0x10:0x18], disc.exe[0x10:0x18])

    def test_pack_overflow_is_exact(self):
        block, _, chunk, _ = fake_block(gz=False)
        items = [insert.Item(block.cels, bytes(200), 0x2C, 'cels')]
        with self.assertRaisesRegex(ValueError, r'200 bytes for 96 bytes of room \(\+104\)'):
            insert.pack(1, chunk, items)

    def test_first_stream_stays_at_the_chunk_start(self):
        chunk = bytes(100)
        items = [insert.Item(types.SimpleNamespace(offset=o, size=n, raw=b'', gzip=False), b'x' * m, 0, str(o))
                 for o, n, m in ((0, 40, 10), (40, 60, 30))]
        insert.pack(1, chunk, items)
        self.assertEqual([i.new_offset for i in items], [0, 10])

    def test_shared_font_descriptor(self):
        font, exe, chunk, _ = fake_block(gz=False)
        exe[0x40:0x54] = exe[0x20:0x34]                                 # the English font's descriptor
        disc = types.SimpleNamespace(exe=bytes(exe), spans={1: (1000, 0)}, chunk=lambda n: chunk)
        english = types.SimpleNamespace(address=blocks.EXE_BASE + 0x40, chunk=1, id='E')
        moved = insert.direct_write(blocks.EXE, 0x24, exe[0x24:0x28], (0x500).to_bytes(4, 'big'))
        config = {'palette': [7] * 16, 'palette_offset': 4}
        with mock.patch.object(insert, 'shares', lambda *a: [(english, font, config)]):
            words, palette = insert.shared_fonts(disc, {}, [moved])
            self.assertEqual(insert.shared_sizes(disc, {}, [(font, 40)]), [(english, 40)])
        self.assertEqual((words['offset'], words['data']), (0x44, (0x500).to_bytes(4, 'big') + bytes(exe[0x28:0x30])))
        self.assertEqual((palette['offset'], palette['data']), (1004, b'\0\7' * 16))

    def test_right_edge_kept(self):
        block, exe, _, o = fake_block(gz=False)
        exe[0x60:0x62] = [70, 9]
        struct.pack_into('>4I', exe, 0x70, block.address, 0, 0x06004123, 0)
        screens = {'s': {'insert': {'right': [{'columns': 0x06004060, 'screen': 0x06004070, 'count': 2}]}}}
        maps = {o[1]: struct.pack('>2H4H', 2, 2, 0, 0, 0, 0)}
        self.assertEqual([(w['offset'], w['data']) for w in insert.moved_columns(bytes(exe), [(block, b'', maps)], screens)],
                         [(0x60, bytes([72, 9]))])

    def test_budget(self):
        exe = bytearray(0x200)
        struct.pack_into('>4I', exe, 0x40, 0x06004020, 2 << 16, 0x06004080, 3 << 16)
        block = types.SimpleNamespace(address=0x06004080, size=320)
        budget = [{'table': '06004040', 'bank': 3, 'cells': 4}]
        self.assertEqual(insert.screen_banks(bytes(exe), 0x06004080), [(0x06004040, 3)])
        insert.check_budget(bytes(exe), [(block, 14)], budget)
        with self.assertRaisesRegex(ValueError, r'bank 3: \+5 cels, free 4'):
            insert.check_budget(bytes(exe), [(block, 15)], budget)
        with self.assertRaisesRegex(ValueError, 'free 0'):
            insert.check_budget(bytes(exe), [(block, 11)], [])


class MissingTests(unittest.TestCase):
    def test_inside_or_replaced(self):
        old = {'WINS': [[0, 0, 9, 9]], 'same': [[0, 0, 9, 9]], 'part': [[1, 1, 5, 5]], 'gone': [[20, 0, 29, 9]]}
        self.assertEqual(qa_screens.missing(old, {'WINS': [[0, 0, 5, 9]]}), ['gone'])
        self.assertEqual(qa_screens.missing(old, {}), ['WINS', 'gone', 'same'])

    def test_text_added_to_an_empty_map(self):
        old = [[b'.'] * 4 for _ in range(3)]
        new = [[b'.'] * 4, [b'.', b'a', b'.', b'b'], [b'.'] * 4]
        self.assertEqual(qa_screens.added_text(old, new), ([], [[b'a', b'.', b'b']]))
        self.assertEqual(qa_screens.added_text(new, old), (new, old))
        self.assertEqual(qa_screens.added_text(old, old * 2), ([[b'.']], [[b'.']]))


if __name__ == '__main__':
    unittest.main()
