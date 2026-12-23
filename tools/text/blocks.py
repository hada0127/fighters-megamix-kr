"""Menu text blocks: one cel descriptor of 1ST_READ.DAT with its cels and maps, as dot images.

A block is a `G-<chunk>-<offset>` row of text/catalog.csv; its `source` column names the descriptor
address (`341:9124/desc06084604`). Formats: tools/gfx/descriptors.py. Map entry = cel number | palette << 12
(no menu text map uses flip bits)."""
import os
import re
import struct
import sys
import zlib

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path[:0] = [os.path.join(ROOT, 'tools', d) for d in ('fmm', 'gfx')]
import archive  # noqa: E402
import vdp2  # noqa: E402

EXE = '1ST_READ.DAT'
EXE_BASE, LWRAM, VDP1 = 0x06004000, 0x00200000, 0x05C63000
SEL, SEL_BASE = 'SEL_DATA.DAT', 0x05C7B800       # code overlay with the BACKUP UTILITY and BACKUP DEBUG screens, in VDP1 VRAM
CELL = 8


def u32(data, offset):
    return struct.unpack_from('>I', data, offset)[0]


class Stream:
    """One gzip member or raw run of a chunk (or of the executable)."""

    def __init__(self, data, offset, raw_size=None):
        self.offset = offset
        self.gzip = data[offset:offset + 2] == b'\x1f\x8b'
        if self.gzip:
            d = zlib.decompressobj(31)
            self.raw = d.decompress(data[offset:]) + d.flush()
            self.size = len(data) - offset - len(d.unused_data)
        else:
            if raw_size is None:                      # raw map: its size follows from {w, h}
                w, h = struct.unpack_from('>HH', data, offset)
                raw_size = 4 + 2 * w * h
            self.raw = bytes(data[offset:offset + raw_size])
            self.size = raw_size


def has_header(data, offset):
    """False for a map list entry that is no {w, h} map (its size is set by code, e.g. glyph tables)."""
    w, h = struct.unpack_from('>HH', data, offset)
    return data[offset:offset + 2] == b'\x1f\x8b' or 0 < w <= 128 and 0 < h <= 128


class Block:
    """Descriptor `address` whose cels and maps lie in `chunk` ('exe' = the executable itself)."""

    def __init__(self, block_id, chunk, address, exe, chunk_data):
        self.id, self.chunk, self.address = block_id, chunk, address
        at = address - EXE_BASE
        ident, self.size, map_list, src = struct.unpack_from('>4I', exe, at)
        self.base = EXE_BASE if chunk == 'exe' else VDP1 if src >= VDP1 else LWRAM
        self.src_pointer, self.size_field = at + 12, at + 4
        self.cels = Stream(chunk_data, src - self.base, self.size)
        self.map_pointers = {}                         # map offset -> file offset of its pointer in the executable
        self.maps = {}                                 # map offset -> Stream
        self.widths = {}                               # offset -> width of a table taken in by add_table
        self.tables = {}                               # offset -> pointer of the map list entries that are no maps
        for i in range(ident >> 16):
            pointer = map_list - EXE_BASE + 4 * i
            offset = u32(exe, pointer) - self.base
            if 0 <= offset < len(chunk_data):
                if has_header(chunk_data, offset):
                    self.map_pointers[offset] = pointer
                    self.maps[offset] = Stream(chunk_data, offset)
                else:
                    self.tables[offset] = pointer
        self.cells = vdp2.decode_cells(self.cels.raw[:self.size], 4)

    def add_table(self, chunk_data, offset, entries, width):
        """Treat a glyph table (map entries without a {w, h} header) as a map `width` cells wide: glyphs of that width
        lie below each other."""
        self.widths[offset] = width
        self.map_pointers[offset] = self.tables[offset]
        self.maps[offset] = Stream(chunk_data, offset, entries * 2)

    def move_list(self, at, maps):
        """The game reads `maps` from a new pointer list at address `at` in the executable. A number that is no
        map of the block names a new one: a copy of the map before it."""
        for i, offset in enumerate(maps):
            if offset not in self.maps:
                self.maps[offset] = self.maps[maps[i - 1]]
            self.map_pointers[offset] = at - EXE_BASE + 4 * i

    def map_cells(self, offset):
        """(w, h, [map entries])."""
        raw = self.maps[offset].raw
        if offset in self.tables:
            return self.widths[offset], len(raw) // 2 // self.widths[offset], struct.unpack(f'>{len(raw) // 2}H', raw)
        w, h = struct.unpack_from('>HH', raw)
        return w, h, struct.unpack_from(f'>{w * h}H', raw, 4)

    def image(self, offset):
        """Rows of dot indices of one map."""
        w, h, entries = self.map_cells(offset)
        if any(e & 0xC00 for e in entries):
            raise ValueError(f'{self.id} map {offset}: flip bits are not supported')
        cells = [self.cells[e & 0x3FF] for e in entries]
        return [[cells[(y // CELL) * w + x // CELL][y % CELL * CELL + x % CELL] for x in range(w * CELL)]
                for y in range(h * CELL)]


def split_source(source):
    """(chunk, descriptor address) of a catalog `source` value, None for a row without a descriptor."""
    m = re.fullmatch(r'(\w+):\w+/desc([0-9a-f]{8})', source)
    return (int(m[1]) if m[1].isdigit() else m[1], int(m[2], 16)) if m else None


class Disc:
    """The unmodified executable, code overlay and FMM archive, with blocks read on demand."""

    def __init__(self, files):
        self.exe, self.archive = files[EXE], files['FMM_DATA.DAT']
        self.spans = archive.chunks(self.exe, self.archive)
        self.code = {EXE: (EXE_BASE, self.exe), SEL: (SEL_BASE, files[SEL])}   # files with strings: (address, bytes)

    def chunk(self, number):
        if number == 'exe':
            return self.exe
        lo, hi = self.spans[number]
        return self.archive[lo:hi]

    def block(self, block_id, source):
        chunk, address = split_source(source)
        return Block(block_id, chunk, address, self.exe, self.chunk(chunk))


def load_files(files_dir):
    """The disc files a Disc needs, from an extracted folder."""
    out = {}
    for name in (EXE, SEL, 'FMM_DATA.DAT'):
        with open(os.path.join(files_dir, name), 'rb') as f:
            out[name] = f.read()
    return out
