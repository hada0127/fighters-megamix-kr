import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest


spec = importlib.util.spec_from_file_location('vdp2', Path(__file__).parents[1] / 'tools/gfx/vdp2.py')
vdp2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vdp2)


def synthetic_state():
    """320x224 screen, NBG0 4bpp 1-word aux-1 pattern names, map page at 0x40000, CRAM mode 0."""
    regs = [0] * 256
    regs[vdp2.TVMD] = 0x8000                     # display on, 320 dots, 224 lines
    regs[vdp2.BGON] = 0x0001                     # NBG0 on
    regs[vdp2.PNCN0] = 0xC000                    # 1 word, aux mode 1, no supplement bits
    regs[vdp2.MPABN0] = 0x2020                   # planes A, B = map 0x20 -> 0x40000
    regs[vdp2.MPABN0 + 1] = 0x2020
    regs[vdp2.PRINA] = 0x0007
    regs[vdp2.SCROLL[0] + 4] = 1                 # zoom 1.0
    regs[vdp2.SCROLL[0] + 6] = 1
    vram = bytearray(0x80000)
    cram = bytearray(0x1000)
    cell = [0] * 64
    cell[0], cell[9] = 1, 2                     # dot (0,0) colour 1, dot (1,1) colour 2
    vram[0x20:0x40] = vdp2.encode_cells([cell], 4)
    struct.pack_into('>H', vram, 0x40000, 0x3001)    # cell (0,0): palette 3, char 1
    struct.pack_into('>H', cram, (3 * 16 + 1) * 2, 0x001F)  # red
    struct.pack_into('>H', cram, (3 * 16 + 2) * 2, 0x7C00)  # blue
    return {'regs': regs, 'vram': bytes(vram), 'cram': bytes(cram)}


class CelCodecTests(unittest.TestCase):
    def test_roundtrip_both_depths(self):
        data = bytes(range(256)) * 2
        for bpp in (4, 8):
            self.assertEqual(vdp2.encode_cells(vdp2.decode_cells(data, bpp), bpp), data)

    def test_4bpp_dot_order_is_high_nibble_first(self):
        cell = vdp2.decode_cells(bytes([0x12]) + bytes(31), 4)[0]
        self.assertEqual(cell[:3], [1, 2, 0])

    def test_rejects_partial_cell_and_wide_dot(self):
        with self.assertRaises(ValueError):
            vdp2.decode_cells(bytes(33), 4)
        with self.assertRaises(ValueError):
            vdp2.encode_cells([[16] + [0] * 63], 4)


class PatternNameTests(unittest.TestCase):
    def cfg(self, **kw):
        c = dict(bpp=4, char2x2=False, pn_words=1, aux=1, supp_char=0, supp_pal=0)
        c.update(kw)
        return c

    def word(self, w, size=2):
        return struct.pack('>H' if size == 2 else '>I', w)

    def test_aux1_uses_12_bit_char_and_supplement_high_bits(self):
        cn, pal, hf, vf = vdp2.pattern(self.cfg(supp_char=4), self.word(0xD281), 0)
        self.assertEqual((cn, pal, hf, vf), (0x1281, 0xD, 0, 0))

    def test_aux0_has_flip_bits(self):
        cn, pal, hf, vf = vdp2.pattern(self.cfg(aux=0), self.word(0x2C05), 0)
        self.assertEqual((cn, pal, hf, vf), (5, 2, 1, 1))

    def test_256_colour_palette_is_bits_14_12(self):
        _, pal, _, _ = vdp2.pattern(self.cfg(bpp=8), self.word(0x3010), 0)
        self.assertEqual(pal, 0x30)

    def test_two_word(self):
        cfg = self.cfg(pn_words=2)
        self.assertEqual(vdp2.pattern(cfg, self.word(0xC0051234, 4), 0), (0x1234, 5, 1, 1))


class RenderTests(unittest.TestCase):
    def test_layer_colours_transparency_and_tile_repeat(self):
        state = synthetic_state()
        rows = vdp2.render_layer(state, 0)
        self.assertEqual((len(rows[0]), len(rows)), (320, 224))
        self.assertEqual(rows[0][0], 0x001F)
        self.assertEqual(rows[1][1], 0x7C00)
        self.assertIsNone(rows[0][1])               # dot value 0 is transparent
        self.assertIsNone(rows[0][8])               # next cell: char 0 is empty

    def test_composite_falls_back_to_back_screen(self):
        state = synthetic_state()
        vram = bytearray(state['vram'])
        struct.pack_into('>H', vram, 0x7FFFE, 0x03E0)  # back screen colour word
        state['regs'][0x56], state['regs'][0x57] = 0x0003, 0xFFFF
        state['vram'] = bytes(vram)
        out = vdp2.composite(state, {0: vdp2.render_layer(state, 0)})
        self.assertEqual(out[0][0], 0x001F)
        self.assertEqual(out[0][1], 0x03E0)

    def test_rgb8_matches_core_output(self):
        self.assertEqual(vdp2.rgb8(0x7FFF), (248, 248, 248))

    def test_bitmap_layer_rejected(self):
        state = synthetic_state()
        state['regs'][vdp2.CHCTLA] = 0x0002
        with self.assertRaises(ValueError):
            vdp2.render_layer(state, 0)


class UsageTests(unittest.TestCase):
    def test_used_and_free_cells(self):
        u = vdp2.usage(synthetic_state())['nbg0']
        self.assertEqual(u['cells_used'], 2)          # char 0 (empty map words) and char 1
        self.assertEqual(u['cells_reachable'], 4096)
        self.assertEqual(u['char_window'], [0, 0x20000])
        self.assertEqual(u['free_runs'], [[0x40, 0x20000]])

    def test_free_runs_minimum_size(self):
        self.assertEqual(vdp2.free_runs([(0x100, 0x180)], 0, 0x400, 0x100), [(0x0, 0x100), (0x180, 0x400)])
        self.assertEqual(vdp2.free_runs([(0x80, 0x100)], 0, 0x180, 0x100), [])


class StateFileTests(unittest.TestCase):
    def test_load_state_swaps_little_endian_words(self):
        def var(name, data):
            return bytes([len(name)]) + name + struct.pack('<I', len(data)) + data
        regs = struct.pack('<256H', *([0x81C3] + [0] * 255))
        body = var(b'RawRegs', regs) + var(b'VRAM', b'\x34\x12' * 4) + var(b'CRAM', b'\x78\x56')
        blob = bytes(32) + b'VDP2'.ljust(32, b'\0') + struct.pack('<I', len(body)) + body
        with tempfile.NamedTemporaryFile(suffix='.state') as f:
            f.write(blob)
            f.flush()
            s = vdp2.load_state(f.name)
        self.assertEqual(s['regs'][0], 0x81C3)
        self.assertEqual(s['vram'][:2], b'\x12\x34')
        self.assertEqual(s['cram'], b'\x56\x78')


if __name__ == '__main__':
    unittest.main()
