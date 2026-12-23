"""Synthetic checks for the T1 catalog helpers (no game data)."""
import importlib.util
import struct
import sys
import tempfile
import unittest
from pathlib import Path

GFX = Path(__file__).parents[1] / 'tools/gfx'
sys.path.insert(0, str(GFX))


def load(name):
    spec = importlib.util.spec_from_file_location(name, GFX / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


desc = load('descriptors')
prov = load('provenance')


class MapDimsTests(unittest.TestCase):
    def test_header_map_accepted(self):
        data = struct.pack('>HH4H', 2, 2, 0, 1, 0x0402, 0xF003)  # flip and palette bits ignored
        self.assertEqual(desc.map_dims(data, 4), (2, 2, 3))

    def test_cel_out_of_range_rejected(self):
        data = struct.pack('>HH1H', 1, 1, 9)
        self.assertIsNone(desc.map_dims(data, 4))

    def test_short_stream_rejected(self):
        self.assertIsNone(desc.map_dims(struct.pack('>HH', 4, 4), 99))


class FindDescriptorsTests(unittest.TestCase):
    def test_descriptor_after_its_map_list(self):
        base = desc.EXE_BASE
        mem = bytearray(64)
        struct.pack_into('>2I', mem, 0, desc.LWRAM + 0x100, desc.LWRAM + 0x200)  # map list
        struct.pack_into('>4I', mem, 8, 3 << 16, 64, base, desc.LWRAM + 0x40)
        found = desc.find_descriptors(bytes(mem), base, base, base + len(mem))
        self.assertEqual(found[base + 8], (3, 64, [desc.LWRAM + 0x100, desc.LWRAM + 0x200], desc.LWRAM + 0x40))

    def test_bad_size_ignored(self):
        base = desc.EXE_BASE
        mem = struct.pack('>4I', 1 << 16, 33, base, desc.LWRAM)
        self.assertEqual(desc.find_descriptors(mem, base, base, base + 16), {})


class SectionTests(unittest.TestCase):
    def test_variable_returned_in_hardware_order(self):
        var = b'\x01\x02\x03\x04'
        body = bytes([4]) + b'VRAM' + len(var).to_bytes(4, 'little') + var
        state = bytes(32) + b'VDP2'.ljust(32, b'\0') + len(body).to_bytes(4, 'little') + body
        with tempfile.NamedTemporaryFile(suffix='.state') as f:
            f.write(state)
            f.flush()
            self.assertEqual(prov.section(f.name, b'VDP2', b'VRAM'), b'\x02\x01\x04\x03')
            with self.assertRaises(ValueError):
                prov.section(f.name, b'VDP1', b'VRAM')


if __name__ == '__main__':
    unittest.main()
