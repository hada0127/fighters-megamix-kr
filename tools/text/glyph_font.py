"""Hangul for text the game draws letter by letter: new glyphs in the game's own font + re-encoded strings.

The drawer (0x0600B454) looks a character up as table[(code - base) * w * h] for any code up to 255, so a font of
w x h cells grows by syllables appended to its table and cels; no code changes. Configuration, in the
data/screens/<screen>.toml that owns the font block:

[insert.font."<block_id>"]
glyphs   characters of the original table;  cell = [w, h] cells of one;  base = code of the first
rows     block ids of the strings rows ("F-..."), map = "exe" or "sel";  strings = [[first, end], ...] addresses in the
         executable or in the overlay SEL_DATA.DAT (blocks.py)
alias    {"<code character>" = "<text character>"} when the strings do not use ASCII for it (e.g. "@" = " ")
style + the placement options of insert.py for a syllable in its cell (style zoom = zoom)
centre   addresses of strings to centre in any case (a full slot does not show an alignment, or two tables share it)

A string keeps its slot length and its alignment (padding left, right or on both sides).

[insert.redraw."<block_id>"] is for a font without room to grow: a Korean word replaces the letters of an English one.
rows     as above;  word = the Korean word that every row ends with
first    first cel;  cell = [w, h] cels of one letter, cels in row order;  style + placement options as above
exe      [[address, "old hex", "new hex"], ...] code strings in the executable that spell the word"""
import re

import blocks
from blocks import CELL, EXE_BASE


def slots(code, ranges):
    """[(file name, file offset, address, bytes)] of the NUL-terminated strings inside the address ranges.
    code = {file name: (address, bytes)}."""
    out = []
    for first, end in ranges:
        name, base, data = next((n, b, d) for n, (b, d) in code.items() if b <= first < end <= b + len(d))
        out += [(name, first - base + m.start(), first + m.start(), m[0])
                for m in re.finditer(rb'[\x20-\x7e]+(?=\0)', data[first - base:end - base])]
    return out


def pad(text, slot, centre=False):
    """text in a slot as long as the original one, padded where the original is (or on both sides)."""
    room = len(slot) - len(text)
    if room < 0:
        raise ValueError(f'{text!r} is longer than its {len(slot)}-character slot')
    left, right = len(slot) - len(slot.lstrip()), len(slot) - len(slot.rstrip())
    before = room // 2 if centre or left and right else room if left else 0
    return ' ' * before + text + ' ' * (room - before)


def table_stream(block, exe, chunk, glyphs, w, h):
    """The font's character table as a map stream of the block (its map has no {w, h} header)."""
    pointer = blocks.u32(exe, block.address - EXE_BASE + 8) - EXE_BASE
    offset = blocks.u32(exe, pointer) - block.base
    return offset, pointer, blocks.Stream(chunk, offset, glyphs * w * h * 2)


def extend(block, code_files, chunk, config, rows, paint):
    """(cels, {table offset: bytes}, [(file name, file offset, old, new string)]); the table becomes the only map of the
    block. code_files = {file name: (address, bytes)}; paint(syllable, w, h) -> dot rows of one glyph."""
    (w, h), base, alias = config['cell'], config['base'], config.get('alias', {})
    offset, pointer, stream = table_stream(block, code_files[blocks.EXE][1], chunk, config['glyphs'], w, h)
    block.maps, block.map_pointers = {offset: stream}, {offset: pointer}
    if block.cels.offset < offset < block.cels.offset + block.cels.size:    # the size field runs on over the table
        block.cels = blocks.Stream(chunk, block.cels.offset, offset - block.cels.offset)
        block.cells = block.cells[:block.cels.size // 32]
    code = {alias.get(chr(base + i), chr(base + i)): base + i for i in range(config['glyphs'])}
    index = {tuple(c): i for i, c in reversed(list(enumerate(block.cells)))}
    cells, table = [list(c) for c in block.cells], bytearray(stream.raw)
    for syllable in sorted({c for r in rows for c in r['ko'] if c not in code}):
        code[syllable] = base + len(table) // (w * h * 2)
        image = paint(syllable, w, h)
        for cy in range(h):
            for cx in range(w):
                cel = tuple(image[cy * CELL + y][cx * CELL + x] for y in range(CELL) for x in range(CELL))
                if cel not in index:
                    index[cel] = len(cells)
                    cells.append(list(cel))
                table += index[cel].to_bytes(2, 'big')
    if max(code.values()) > 0xFF:
        raise ValueError(f'{block.id}: {len(code)} characters do not fit codes up to 255')
    korean = {r['source_text']: r['ko'] for r in rows}
    changes, found = [], set()
    for name, at, address, old in slots(code_files, config['strings']):
        slot = ''.join(alias.get(chr(c), chr(c)) for c in old)
        if slot.strip() in korean:
            found.add(slot.strip())
            text = pad(korean[slot.strip()], slot, address in config.get('centre', ()))
            changes.append((name, at, old, bytes(code[c] for c in text)))
    if found != korean.keys():
        raise ValueError(f'{block.id}: strings not found: {sorted(korean.keys() - found)}')
    return cells, {offset: bytes(table)}, changes


def redraw(block, config, rows, paint):
    """(new raw cels of the block, [(executable file offset, old, new)])."""
    word, (w, h) = config['word'], config['cell']
    if not all(r['ko'].endswith(word) for r in rows):
        raise ValueError(f'{block.id}: the strings rows do not end with {word!r}')
    cells = [list(c) for c in block.cells]
    at = config['first']
    for syllable in word:
        image = paint(syllable, w, h)
        for cy in range(h):
            for cx in range(w):
                cells[at] = [image[cy * CELL + y][cx * CELL + x] for y in range(CELL) for x in range(CELL)]
                at += 1
    return cells, [(a - EXE_BASE, bytes.fromhex(old), bytes.fromhex(new)) for a, old, new in config['exe']]
