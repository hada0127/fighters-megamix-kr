#!/usr/bin/env python3
"""Build the pause command-list blocks: text/movelist CSVs + repo fonts + the game's input icons -> bytes.

The block format is described at the top of tools/pausecmd/pausecmd.src (its reader). One screen is 88 x 56 cells:
13 lines of 4 cell rows from row 2: header (character, page), 11 moves, footer (key guide). A move is
name | input icons | condition; one whose input does not fit beside the name takes two lines.
Text is drawn with tools/font in the 'movename' style without its outline (the panel gives the contrast), one 16x16
glyph per syllable; the 24x24 input icons are the training mode's own (chunk 347), read from the disc at build time."""
import csv
import functools
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'tools/pausecmd'), str(ROOT / 'tools/font')]
import movelist  # noqa: E402
import styled  # noqa: E402

COLS, LEFT, RIGHT = 88, 4, 84                       # screen cells; text stays inside LEFT..RIGHT
MOVES_PER_PAGE, LINES = 11, 13
SLICE = 144                                         # characters uploaded per frame
CHAR0, MAX_CHARS = 0xB80, 8 * SLICE
TEXT, HEAD, COND, YELLOW, RED, BLUE, GREEN, CYAN = range(5, 13)     # NBG2 palettes 5-12
BLANK, RULE = 0, 1                                  # first two characters
ICON_CHUNK, ICON_TILES, ICON_MAPS = 347, 17278, 22896    # 4bpp cells; 3 x 3 cell maps from token 0x61
ICON_VALUES = {0: 0, 1: 3, 2: 1, 3: 2, 4: 1, 5: 2, 7: 2, 8: 1, 9: 2, 10: 1, 11: 2}   # game dot -> our dot
ARROWS = {'↙': 0x61, '↓': 0x62, '↘': 0x63, '←': 0x64, '→': 0x65, '↖': 0x66, '↑': 0x67, '↗': 0x68,
          '+': 0x71, 'P': 0x72, 'K': 0x73, 'D': 0x74}


def bgr(r, g, b):
    return b << 10 | g << 5 | r


PANEL, BAND, BLACK, WHITE = bgr(2, 3, 9), bgr(3, 7, 21), 0, bgr(31, 31, 31)
# Four colours per palette = dot values 0-3. Text: 0 background, 1 glyph, 2 ruled line. Icons: 1 outline, 2 fill, 3 letter.
PALETTES = [(PANEL, WHITE, BLACK, WHITE), (BAND, bgr(31, 29, 8), BAND, WHITE), (PANEL, bgr(18, 24, 31), BLACK, WHITE),
            (PANEL, BLACK, 0x03DA, WHITE), (PANEL, BLACK, 0x081F, WHITE), (PANEL, BLACK, 0x7CC1, WHITE),
            (PANEL, BLACK, 0x03E0, WHITE), (PANEL, BLACK, 0x7FE0, WHITE)]
FOOTER = [('i', 0x65, 0), ('t', '짧게', 1), ('i', 0x6D, 2), ('t', '누른 채', 1), ('i', 0x64, 6), ('i', 0x65, 0),
          ('t', '쪽 넘김', 1), ('t', 'START', 6), ('t', '닫기', 1)]     # (kind, content, cells before it)


def icon_palette(token):
    return {0x72: BLUE, 0x73: RED, 0x74: GREEN, 0x75: GREEN, 0x77: CYAN}.get(token, RED if 0x69 <= token <= 0x70
                                                                              else YELLOW)


@functools.cache
def text_style():
    return dict(styled.load_style(ROOT / 'data/styles/movename.toml'), outline=0)


def rows_to_bytes(dots, x0, y0):
    """8 bytes (one bit per dot, left = high bit) of the 8x8 cell at (x0, y0) of a set of dots."""
    return bytes(sum(1 << (7 - x) for x in range(8) if (x0 + x, y0 + y) in dots) for y in range(8))


@functools.cache
def glyph_bitmaps(text):
    """32-byte 16x16 glyphs (4 cells, column by column) of a run without spaces, centred in whole glyphs; closing
    marks lean on the glyph before them and '(' on the one behind."""
    dots = set(styled.paint_style(text, text_style())[0])
    left, right = min(x for x, _ in dots), max(x for x, _ in dots)
    up = max(0, max(y for _, y in dots) - 15)       # descenders ('(' ',') move up into the 16 rows
    count = (right - left) // 16 + 1
    spare = count * 16 - (right - left + 1)
    shift = (spare if text == '(' else 0 if text[0] in ',!)' else spare // 2) - left
    dots = {(x + shift, y - up) for x, y in dots}
    return [b''.join(rows_to_bytes(dots, 16 * k + 8 * c, 8 * r) for c in range(2) for r in range(2))
            for k in range(count)]


class Glyphs:
    """Characters of one block: 2-plane ones (blank, rule, icons) and then 1-plane text glyphs."""

    def __init__(self, icon_chunk):
        self.icon_chunk = icon_chunk
        self.icons, self.text = {}, {}              # token / glyph bitmap -> index

    def icon_code(self, token):
        """(kind, palette, index) of an input token."""
        return 'i', icon_palette(token), self.icons.setdefault(token, len(self.icons))

    def text_codes(self, text, palette):
        """Codes of a text: one 16-dot glyph per syllable, other characters drawn as runs cut every 16 dots;
        a space is one 8-dot column (none behind a comma, whose glyph is mostly empty)."""
        out = []
        for part in re.findall(r'[가-힣]| |[^가-힣 ]+', text.replace(', ', ',')):
            if part == ' ':
                out.append(('s', 1))
                continue
            if any(ch in ARROWS and ord(ch) > 0x7F for ch in part):     # an input quoted in a condition
                out += [self.icon_code(ARROWS[ch]) for ch in part]
                continue
            for bitmap in glyph_bitmaps(part):
                out.append(('t', palette, self.text.setdefault(bitmap, len(self.text))))
        return out

    def two_plane(self):
        return 2 + 12 * len(self.icons)

    def count(self):
        return self.two_plane() + 4 * len(self.text)

    def icon_bytes(self, token):
        """12 characters, column by column: the 24x24 icon from row 4 of a 24x32 cell, ruled at the top."""
        cells = struct.unpack_from('>9H', self.icon_chunk, ICON_MAPS + 18 * (token - 0x61))
        planes = [set(), set()]
        for x in range(24):
            planes[0].add((x, 0))                   # the ruled line is black: dot value 1 of the icon palettes
        for i, cell in enumerate(cells):
            for y in range(8):
                for x in range(8):
                    b = self.icon_chunk[ICON_TILES + 32 * cell + 4 * y + x // 2]
                    v = ICON_VALUES[b >> 4 if x % 2 == 0 else b & 15]
                    for p in range(2):
                        if v >> p & 1:
                            planes[p].add((i % 3 * 8 + x, 4 + i // 3 * 8 + y))
        return b''.join(rows_to_bytes(planes[p], 8 * c, 8 * r) for c in range(3) for r in range(4) for p in range(2))

    def pool(self):
        rule = bytes(8) + b'\xff' + bytes(7)        # dot value 2 in row 0
        return bytes(16) + rule + b''.join(map(self.icon_bytes, self.icons)) + b''.join(self.text)

    def encode(self, codes, palette):
        """Line bytes: blank pattern name of the line, then the codes, filled up to COLS columns."""
        out, col = [], 0
        for code in codes + [('s', None)]:
            if code[0] == 's':
                n = COLS - col if code[1] is None else code[1]
                if n:
                    out.append(n)
                col += n
            else:
                first = 2 + 12 * code[2] if code[0] == 'i' else self.two_plane() + 4 * code[2]
                out.append(code[1] << 12 | CHAR0 + first)
                col += width([code])
        if col != COLS:
            raise ValueError(f'line is {col} columns wide')
        return struct.pack(f'>{len(out) + 1}H', palette << 12 | CHAR0 + BLANK, *out)


def width(codes):
    """Screen columns of a code list."""
    return sum({'s': c[1], 't': 2, 'i': 3}[c[0]] for c in codes)


def move_lines(rows, glyphs):
    """[[code list]] = 1 or 2 lines for every move row."""
    names = [glyphs.text_codes(r['ko_name'], TEXT) for r in rows]
    inputs = [[glyphs.icon_code(t) for t in bytes.fromhex(r['input'])] for r in rows]
    conds = [glyphs.text_codes(r['condition_ko'], COND) for r in rows]
    # Input column: behind the widest name that still leaves room for its own input and condition.
    room = RIGHT - LEFT
    fits = [width(n) + 2 + width(i) + (width(c) + 1 if c else 0) <= room for n, i, c in zip(names, inputs, conds)]
    column = max((width(n) for n, ok in zip(names, fits) if ok), default=0) + 2
    out = []
    for n, i, c in zip(names, inputs, conds):
        line = [('s', LEFT)] + n
        if column + width(i) + (width(c) + 1 if c else 0) <= room and width(n) + 2 <= column:
            line += [('s', column - width(n))] + i
            extra = []
        else:
            extra = [[('s', LEFT + 2)] + i]
        if c:
            line += [('s', RIGHT - width(c) - width(line))] + c
        out.append([line] + extra)
    return out


def paginate(items):
    """Moves (1 or 2 lines each) -> pages of MOVES_PER_PAGE lines, never splitting a move."""
    pages, page = [], []
    for item in items:
        if len(page) + len(item) > MOVES_PER_PAGE:
            pages.append(page)
            page = []
        page = page + item
    return pages + [page]


def header(name, page, pages, glyphs):
    title = glyphs.text_codes(f'{name} 기술표', HEAD)
    number = glyphs.text_codes(f'{page}/{pages}', HEAD)
    return [('s', LEFT)] + title + [('s', RIGHT - LEFT - width(title) - width(number))] + number


def footer(glyphs):
    out = [('s', LEFT)]
    for kind, content, gap in FOOTER:
        out += [('s', gap)] * bool(gap) + (glyphs.text_codes(content, COND) if kind == 't' else [glyphs.icon_code(content)])
    return out


def block(char, name, rows, flag_sets, icon_chunk):
    """The list block of one character. rows = CSV rows, flag_sets = two lists of listed row numbers."""
    glyphs = Glyphs(icon_chunk)
    items = move_lines(rows, glyphs)
    lines, index, sets = [], {}, []                 # encoded later: the text glyphs follow all icons

    def line_no(codes, palette):
        key = (tuple(codes), palette)
        if key not in index:
            index[key] = len(lines)
            lines.append(key)
        return index[key]
    for listed in flag_sets:
        pages = paginate([items[k] for k in listed])
        sets.append([[line_no(header(name, n, len(pages), glyphs), HEAD)] + [line_no(c, TEXT) for c in page] +
                     [line_no([], TEXT)] * (MOVES_PER_PAGE - len(page)) + [line_no(footer(glyphs), COND)]
                     for n, page in enumerate(pages, 1)])
    if glyphs.count() > MAX_CHARS:
        raise ValueError(f'{name}: {glyphs.count()} characters, room for {MAX_CHARS}')
    colours = b''.join(struct.pack('>4H', *p) for p in PALETTES)
    body = [glyphs.encode(list(codes), palette) for codes, palette in lines]
    tables = 16 + len(colours)
    offsets, pos = [], tables + sum(2 * LINES * len(s) for s in sets)
    for b in body:
        offsets.append(pos)
        pos += len(b)
    table, heads = b'', []
    for s in sets:
        heads += [len(s), tables + len(table)]
        table += b''.join(struct.pack(f'>{LINES}H', *(offsets[k] for k in page)) for page in s)
    out = struct.pack('>8H', char, glyphs.two_plane(), -(-glyphs.count() // SLICE), pos, *heads)
    out += colours + table + b''.join(body) + glyphs.pool()
    if len(out) > 0x7FFF:
        raise ValueError(f'{name}: block of {len(out)} bytes')
    return out


def read_rows(path):
    with open(path, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def slug(name):
    return re.sub(r'[^a-z0-9]', '', name.lower())


def korean_names():
    """{slug: Korean character name} from text/glossary.csv."""
    return {slug(r['source']): r['ko'] for r in read_rows(ROOT / 'text/glossary.csv')}


def blocks(exe, archive):
    """[block bytes] of all 32 characters from the unmodified 1ST_READ.DAT and FMM_DATA.DAT."""
    names = korean_names()
    icon_chunk = movelist.read_chunk(exe, archive, ICON_CHUNK)
    out = []
    for c, fighter in enumerate(movelist.FIGHTERS):
        game = movelist.character(exe, archive, c)
        folder = ROOT / 'text/movelist' / ('' if game['chunk'] is not None else 'external')
        rows = read_rows(folder / f'{slug(fighter)}.csv')
        flags = game['flags'] if game['chunk'] is not None else [[1] * len(rows)]
        sets = [[k for k, f in enumerate(flag) if f] for flag in (flags * 2)[:2]]
        out.append(block(c, names[slug(fighter)], rows, sets, icon_chunk))
    return out
