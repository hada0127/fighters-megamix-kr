#!/usr/bin/env python3
"""Korean menu text -> Expected Writes: text/strings + font/ + data/styles + data/screens on the unmodified disc.

usage: insert.py [--files DIR] [--screen NAME ...] --preview DIR     before/after PNG of every changed map (local only)

patches/korean/generate.py calls writes(files) at build time. A screen is inserted when its data/screens/<screen>.toml
has an [insert] table; each non-`keep` row of text/strings/<screen>.csv with a map is then painted into that map:

  1 erase   the original text is removed from the map image:
              "clear" (default)  every dot becomes 0
              "pattern"          every dot gets the dot of its place in the last cel (an 8x8 background pattern)
              "row"              every row gets the dot of its first column (header bars)
              [[x0, y0, x1, y1], ...]  every row of a rectangle gets the dot left of it (right of it at the map edge)
              {art = N, with = [maps]}  dots of index >= N are artwork behind the text: a covered dot is taken from
                                  the listed maps that show the same artwork, else from the artwork left of it in its row
  2 paint   the Korean line in the row's style; the fill is centred on the original fill (or placed by the options)
  3 cells   all maps of the block share one new deduplicated cel list
  4 pack    the new cels and maps go into the space of the old ones in the chunk (compressed when the original was),
            and the pointers and the size word of the descriptor follow; cels added to a VRAM bank of a
              screen must fit the free gap in patches/korean/vram_budget.toml

[[insert.right]] keeps the right edge of resized maps: `columns` = address of one column byte per map, `screen` = address
of the {descriptor, bank} pairs in the same order, `count` = entries.

[insert.share."<block_id>"] draws an English font's texts with an extended one: `font` = block id of that font (the game
reads the same strings for both), `palette` = 16 new colours at `palette_offset` of the English font's chunk.

[insert.list."<block_id>"] gives maps another pointer list in the executable: `at` = its address, `maps` = map numbers in
order. A number that is no map of the block is a new map, a copy of the one before it, for a strings row to change.

Options of a map = [insert] < [insert.block."<block_id>"] < [insert.map."<chunk>:<offset>"] <
[insert.map."<chunk>:<offset>".text."<source_text>"] (one text of a map that holds several), later ones win:
  erase    above
  boxes    [[x0, y0, x1, y1], ...] places of the text in the map; it is erased (rows as above) and painted in each
  align    left | center (default) | right, of the original fill
  x, y     left/centre/right dot by align, first body line; dy moves the default y
  size     [w, h] cells, a new map size; "fit" = as wide as the text needs, which is then centred (name plates that the
           game places by their width); a map without a strings row is repeated to the new size
  pitch    lines between two lines of one text (default body + 5)
  colours  {"<style index>" = map index} when the block's palette order differs from the style's; 0 = not drawn
  tables   (of a block) {"<offset>" = [entries, glyph width]} glyph tables of the game that use the same cels, taken as
           a map with the glyphs below each other; they are kept unless a strings row names them
  drop     part of the Korean text that stays original artwork and is not painted
Original fill = dots the erase step changed; the whole map when it held no text (a new text is placed by x and y).
Outline dots outside the map are cut; fill dots outside it are an error."""
import argparse
import csv
import functools
import hashlib
import os
import sys
import tomllib

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path[:0] = [os.path.join(ROOT, 'tools', 'text'), os.path.join(ROOT, 'tools', 'font')]
import blocks  # noqa: E402
import dynamic_gzip  # noqa: E402
import glyph_font  # noqa: E402
import styled  # noqa: E402
from blocks import CELL, EXE, archive, vdp2  # noqa: E402

LIMITS = os.path.join(ROOT, 'data', 'fmm_limits.toml')
POINTERS = os.path.join(ROOT, 'data', 'fmm_pointers.csv')
BUDGET = os.path.join(ROOT, 'patches', 'korean', 'vram_budget.toml')
WRITER = 'korean'


def read_csv(path):
    with open(path, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def load_screens(names=()):
    """{screen: toml} of the screens that have an [insert] table (all, or the named ones)."""
    folder, out = os.path.join(ROOT, 'data', 'screens'), {}
    for file in sorted(os.listdir(folder)):
        with open(os.path.join(folder, file), 'rb') as f:
            data = tomllib.load(f)
        if 'insert' in data and (not names or data['screen'] in names):
            out[data['screen']] = data
    return out


@functools.cache
def style(name, zoom):
    return styled.zoomed(styled.load_style(os.path.join(ROOT, 'data', 'styles', name + '.toml')), zoom)


@functools.cache
def painted(text, name, zoom):
    """({(x, y): index}, fill dots, baseline, body lines): fill starts at x = 0, y = 0 is the first body line."""
    spec = style(name, zoom)
    dots, info = styled.paint_style(text, spec)
    fill = {p for p, v in dots.items() if v in spec['fill_rows'] and v != spec.get('outline')}
    left, top = min(x for x, _ in fill), info['baseline'] - info['body'] + 1
    return ({(x - left, y - top): v for (x, y), v in dots.items()}, {(x - left, y - top) for x, y in fill},
            info['body'])


def erase(image, how, siblings=()):
    """(image without its text, set of dots that were text)."""
    h, w = len(image), len(image[0])
    out = [row[:] for row in image]
    if how == 'clear':
        out = [[0] * w for _ in range(h)]
    elif how == 'pattern':
        out = [[image[h - CELL + y % CELL][w - CELL + x % CELL] for x in range(w)] for y in range(h)]
    elif how == 'row':
        out = [[row[0]] * w for row in image]
    elif isinstance(how, dict):
        art = how['art']
        for y in range(h):
            for x in range(w):
                if 0 < image[y][x] < art:
                    seen = {s[y][x] for s in siblings if y < len(s) and x < len(s[0])}
                    behind = {v for v in seen if v >= art}
                    if len(behind) > 1:
                        raise ValueError(f'maps show different artwork at {x},{y}: {sorted(behind)}')
                    left = [v for v in out[y][:x] if v >= art]
                    hidden = all(0 < v < art for v in seen) and left and out[y][x - 1] >= art
                    out[y][x] = behind.pop() if behind else left[-1] if hidden else 0
    else:
        for x0, y0, x1, y1 in how:
            for y in range(y0, y1):
                out[y][x0:x1] = [image[y][x0 - 1] if x0 else image[y][x1] if x1 < w else 0] * (x1 - x0)
    return out, {(x, y) for y in range(h) for x in range(w) if out[y][x] != image[y][x]}


def place(image, removed, row, opts):
    """Paint one strings row into image (in place). removed: dots of the original text it replaces."""
    where = f"{row['block_id']} {row['map']} {row['source_text']!r}"
    lines = row['ko'].replace(opts.get('drop', ''), '', 1).split('\\n')
    parts = [painted(t, row['style'], int(row['zoom'])) for t in lines]
    body = parts[0][2]
    pitch = opts.get('pitch', body + 5)
    x0, x1 = min(x for x, _ in removed), max(x for x, _ in removed)
    y0, y1 = min(y for _, y in removed), max(y for _, y in removed)
    align = opts.get('align', 'center')
    anchor = opts.get('x', {'left': x0, 'center': (x0 + x1 + 1) / 2, 'right': x1 + 1}[align])
    top = opts.get('y', round((y0 + y1 + 1 - body - pitch * (len(lines) - 1)) / 2) + opts.get('dy', 0))
    colours = {int(k): v for k, v in opts.get('colours', {}).items()}
    for i, (dots, fill, _) in enumerate(parts):
        width = max(x for x, _ in fill) + 1
        left = round(anchor - {'left': 0, 'center': width / 2, 'right': width}[align])
        for (x, y), v in dots.items():
            px, py, v = x + left, y + top + i * pitch, colours.get(v, v)
            if v and 0 <= py < len(image) and 0 <= px < len(image[0]):
                image[py][px] = v
            elif (x, y) in fill:
                raise ValueError(f'{where}: {row["ko"]!r} leaves the {len(image[0])}x{len(image)} map at {px},{py}')


def resized(image, size):
    """The image cut or padded (with the last column's / 0 rows') dots to size [w, h] cells."""
    w, h = size[0] * CELL, size[1] * CELL
    out = [(row + [row[-1]] * (w - len(row)))[:w] for row in image[:h]]
    return out + [[0] * w for _ in range(h - len(out))]


def repeated(image, size):
    """The image repeated to size [w, h] cells."""
    return [[image[y % len(image)][x % len(image[0])] for x in range(size[0] * CELL)] for y in range(size[1] * CELL)]


def fitted(row, opts, height):
    """The options with size "fit" worked out for the text of a strings row."""
    if opts.get('size') != 'fit':
        return opts
    dots = [x for x, _ in painted(row['ko'], row['style'], int(row['zoom']))[0]]
    w = -(-(max(dots) - min(dots) + 1) // CELL)
    return {**opts, 'size': [w, height], 'align': 'center', 'x': w * CELL / 2}


def map_options(insert, block, offset):
    """(options of a map, function from a source text to the options of that text)."""
    own = insert.get('map', {}).get(f'{block.chunk}:{offset}', {})
    opts = {**insert, **insert.get('block', {}).get(block.id, {}), **own}
    return opts, lambda text: {**opts, **own.get('text', {}).get(text, {})}


def compose(block, rows, insert):
    """{map offset: (image, changed)} of every map of the block with its Korean rows painted (insert: [insert] table)."""
    by_map, out = {}, {}
    for row in rows:
        if row['style'] != 'keep' and row['ko'] != row['source_text']:
            by_map.setdefault(int(row['map'].split(':')[1]), []).append(row)
    unknown = by_map.keys() - block.maps.keys()
    if unknown:
        raise ValueError(f'{block.id}: no map {sorted(unknown)}')
    for offset in block.maps:
        image = block.image(offset)
        if offset not in by_map:
            size = insert.get('map', {}).get(f'{block.chunk}:{offset}', {}).get('size')
            out[offset] = (repeated(image, size), True) if size else (image, False)
            continue
        opts, of_text = map_options(insert, block, offset)
        boxes = [b for row in by_map[offset] for b in of_text(row['source_text']).get('boxes', [])]
        how = boxes or opts.get('erase', 'clear')
        siblings = [block.image(o) for o in how['with']] if isinstance(how, dict) else ()
        new, removed = erase(image, how, siblings)
        removed = removed or {(x, y) for y in range(len(image)) for x in range(len(image[0]))}
        if 'size' in opts:
            new = resized(new, fitted(by_map[offset][0], opts, len(image) // CELL)['size'])
        for row in by_map[offset]:
            own = fitted(row, of_text(row['source_text']), len(image) // CELL)
            for x0, y0, x1, y1 in own.get('boxes', [[0, 0, len(image[0]), len(image)]]):
                place(new, {(x, y) for x, y in removed if x0 <= x < x1 and y0 <= y < y1}, row, own)
        out[offset] = new, True
    return out


def to_cells(block, images):
    """(cel bytes, {map offset: map bytes}) of a block's images; a cell keeps the palette bits of its position."""
    index, cels, maps = {}, [], {}
    for offset, (image, changed) in images.items():
        w0, h0, old = block.map_cells(offset)
        w, h = len(image[0]) // CELL, len(image) // CELL
        entries = []
        for cy in range(h):
            for cx in range(w):
                cel = tuple(image[cy * CELL + y][cx * CELL + x] for y in range(CELL) for x in range(CELL))
                if cel not in index:
                    index[cel] = len(cels)
                    cels.append(list(cel))
                palette = old[cy * w0 + cx] & 0xF000 if cx < w0 and cy < h0 else old[0] & 0xF000
                entries.append(index[cel] | palette)
        header = [] if offset in block.tables else [w, h]
        maps[offset] = b''.join(v.to_bytes(2, 'big') for v in header + entries)
    if len(cels) > 0x400:
        raise ValueError(f'{block.id}: {len(cels)} cels, a map entry reaches 1024')
    return vdp2.encode_cells(cels, 4), maps


class Item:
    """One stream to store again: old place, new bytes, and the executable words that point at it."""

    def __init__(self, stream, raw, pointer, name, compress=archive.gzip_bytes):
        self.old, self.raw, self.pointer, self.name = stream, raw, pointer, name
        same = raw == stream.raw
        self.data = compress(raw) if stream.gzip and not same else None if same else raw
        self.new_offset = None

    def bytes_of(self, chunk):
        return self.data if self.data is not None else chunk[self.old.offset:self.old.offset + self.old.size]


def free_runs(items):
    """Merged [start, end) runs of the items' old places."""
    runs = []
    for start, end in sorted((i.old.offset, i.old.offset + i.old.size) for i in items):
        if runs and start <= runs[-1][1] + 1:
            runs[-1][1] = max(runs[-1][1], end)
        else:
            runs.append([start, end])
    return runs


def pack(chunk_id, chunk, items, align=2):
    """Give every item a new offset inside the items' old places (largest first, tightest run). An item at the start of
    the chunk stays there: its confirmed pointer is the chunk table, not a word of the executable."""
    runs = free_runs(items)
    room = sum(e - s for s, e in runs)
    need = sum(-(-len(i.bytes_of(chunk)) // align) * align for i in items)
    left = []
    for item in sorted(items, key=lambda i: (i.old.offset > 0, -len(i.bytes_of(chunk)))):
        size = len(item.bytes_of(chunk))
        fits = [r for r in (runs if item.old.offset else runs[:1]) if -(-r[0] // align) * align + size <= r[1]]
        if not fits:
            left.append(item)
            continue
        run = min(fits, key=lambda r: r[1] - r[0])
        item.new_offset = -(-run[0] // align) * align
        run[0] = item.new_offset + size
    if left:
        names = ', '.join(f'{i.name} {len(i.bytes_of(chunk))}' for i in left)
        raise ValueError(f'chunk {chunk_id}: {need} bytes for {room} bytes of room ({need - room:+d}); no place for {names}')
    return room - need


def check_stream(chunk_id, chunk, item, rows, entries):
    """Pointer record and consumer limits of a stream whose place or size changes (data/fmm_pointers.csv, fmm_limits.toml)."""
    if item.old.gzip and item.data is not None:
        kind, file, offset = archive.pointer_for(rows, chunk_id, item.old.offset)
        if item.old.offset == 0 and kind == 'chunk_table':
            pass                                        # pack() leaves it at the start of the chunk
        elif kind not in ('abs_lwram', 'abs_vdp1') or (file, offset) != (EXE, item.pointer):
            raise ValueError(f'{item.name}: pointer {item.pointer:#x} is not the confirmed one')
        archive.check_limits(entries, chunk_id, len(chunk), item.old.size, len(item.data), len(item.old.raw), len(item.raw))


def direct_write(file, offset, old, new):
    return {'writer': WRITER, 'file': file, 'offset': offset, 'expect_sha256': hashlib.sha256(old).hexdigest(),
            'data': new}


def store(disc, chunk_id, work):
    """Expected Writes for [(block, cel bytes, {map: bytes})] of one chunk."""
    chunk = disc.chunk(chunk_id)
    rows, entries = archive.pointer_rows(POINTERS), archive.consumers(LIMITS, chunk_id)
    items, out = [], []
    for block, cels, maps in work:
        items.append(Item(block.cels, cels, block.src_pointer, f'{block.id} cels'))
        items += [Item(block.maps[o], maps[o], block.map_pointers[o], f'{block.id} map {o}', dynamic_gzip.compress)
                  for o in block.maps]
        if len(cels) != block.size:
            at = block.size_field
            out.append(direct_write(EXE, at, disc.exe[at:at + 4], len(cels).to_bytes(4, 'big')))
    for item in items:
        check_stream(chunk_id, chunk, item, rows, entries)
    spare = pack(chunk_id, chunk, items)
    new = bytearray(chunk)
    runs = free_runs(items)
    for start, end in runs:
        new[start:end] = b'\0' * (end - start)
    base = work[0][0].base
    for item in items:
        data = item.bytes_of(chunk)
        new[item.new_offset:item.new_offset + len(data)] = data
        old, address = disc.exe[item.pointer:item.pointer + 4], (base + item.new_offset).to_bytes(4, 'big')
        if address != old:
            out.append(direct_write(EXE, item.pointer, old, address))
    file, lo = (EXE, 0) if chunk_id == 'exe' else ('FMM_DATA.DAT', disc.spans[chunk_id][0])
    out += [direct_write(file, lo + s, chunk[s:e], bytes(new[s:e])) for s, e in runs if chunk[s:e] != new[s:e]]
    return out, spare


def screen_banks(exe, address):
    """[(screen table address, bank)] of the screens that load a descriptor: runs of {descriptor, bank << 16} pairs."""
    def pair(at):
        first, bank = blocks.u32(exe, at), blocks.u32(exe, at + 4)
        return blocks.EXE_BASE <= first < blocks.EXE_BASE + len(exe) and not bank & 0xFFFF and bank >> 16 < 8
    out, at = [], exe.find(address.to_bytes(4, 'big'))
    while at >= 0:
        if at % 4 == 0 and pair(at):
            start = at
            while pair(start - 8):
                start -= 8
            out.append((blocks.EXE_BASE + start, blocks.u32(exe, at + 4) >> 16))
        at = exe.find(address.to_bytes(4, 'big'), at + 1)
    return out


def check_budget(exe, sizes, budget):
    """sizes: [(block, new cel count)]. Cels added to one VRAM bank of a screen must fit its free gap."""
    gaps = {(int(b['table'], 16), b['bank']): b['cells'] for b in budget}
    growth = {}
    for block, cels in sizes:
        for key in screen_banks(exe, block.address):
            growth[key] = growth.get(key, 0) + cels - block.size // 32
    over = [f'screen table {t:08x} bank {b}: {n:+d} cels, free {gaps.get((t, b), 0)}'
            for (t, b), n in sorted(growth.items()) if n > gaps.get((t, b), 0)]
    if over:
        raise ValueError('VRAM budget exceeded: ' + '; '.join(over))


def changed_blocks(disc, screens):
    """[(block, images)] of every block that a listed screen inserts text into."""
    sources = {r['block_id']: r['source'] for r in read_csv(os.path.join(ROOT, 'text', 'catalog.csv'))}
    out = []
    for name, data in screens.items():
        by_block = {}
        for row in read_csv(os.path.join(ROOT, 'text', 'strings', name + '.csv')):
            if ':' in row['map']:
                by_block.setdefault(row['block_id'], []).append(row)
        for block_id, rows in by_block.items():
            if any(r['ko'] != r['source_text'] for r in rows):
                block = disc.block(block_id, sources[block_id])
                sizes = data['insert'].get('block', {}).get(block_id, {}).get('tables', {})
                if {str(o) for o in block.tables} != sizes.keys():
                    raise ValueError(f'{block_id}: glyph tables {sorted(block.tables)} are not the listed `tables`')
                for offset, (entries, width) in sizes.items():
                    block.add_table(disc.chunk(block.chunk), int(offset), entries, width)
                if block_id in data['insert'].get('list', {}):
                    block.move_list(**data['insert']['list'][block_id])
                out.append((block, compose(block, rows, data['insert'])))
    return out


def glyph_painter(block_id, config):
    """paint(syllable, w, h) of glyph_font.py: dot rows of one syllable placed in a w x h cell letter."""
    def paint(syllable, w, h):
        image = [[0] * (w * CELL) for _ in range(h * CELL)]
        place(image, {(0, 0), (w * CELL - 1, h * CELL - 1)},
              {'block_id': block_id, 'map': 'font', 'source_text': syllable, 'ko': syllable,
               'style': config['style'], 'zoom': config.get('zoom', 1)}, config)
        return image
    return paint


def font_jobs(disc, screens, kind):
    """(block, configuration, strings rows, paint) of every [insert.<kind>."<block_id>"] table."""
    sources = {r['block_id']: r['source'] for r in read_csv(os.path.join(ROOT, 'text', 'catalog.csv'))}
    for name, data in screens.items():
        rows = read_csv(os.path.join(ROOT, 'text', 'strings', name + '.csv'))
        for block_id, config in data['insert'].get(kind, {}).items():
            yield (disc.block(block_id, sources[block_id]), config,
                   [r for r in rows if r['block_id'] in config['rows']], glyph_painter(block_id, config))


def extended_fonts(disc, screens):
    """[(block, cel bytes, maps, string changes)] of the fonts with an [insert.font] table (glyph_font.py)."""
    out = []
    for block, config, rows, paint in font_jobs(disc, screens, 'font'):
        cells, maps, changes = glyph_font.extend(block, disc.code, disc.chunk(block.chunk), config, rows, paint)
        out.append((block, vdp2.encode_cells(cells, 4), maps, changes))
    return out


def redrawn_fonts(disc, screens):
    """[(block, cel bytes, executable changes)] of the raw fonts with an [insert.redraw] table; same size and place."""
    out = []
    for block, config, rows, paint in font_jobs(disc, screens, 'redraw'):
        if block.cels.gzip:
            raise ValueError(f'{block.id}: redraw needs raw cels')
        cells, changes = glyph_font.redraw(block, config, rows, paint)
        out.append((block, vdp2.encode_cells(cells, 4), changes))
    return out


def shares(disc, screens):
    """(English font, the font it is drawn with, configuration) of every [insert.share] table."""
    sources = {r['block_id']: r['source'] for r in read_csv(os.path.join(ROOT, 'text', 'catalog.csv'))}
    for data in screens.values():
        for block_id, config in data['insert'].get('share', {}).items():
            yield *(disc.block(b, sources[b]) for b in (block_id, config['font'])), config


def shared_sizes(disc, screens, sizes):
    """check_budget entries of the shared fonts."""
    cels = {b.id: n for b, n in sizes}
    return [(block, cels.get(font.id, font.size // 32)) for block, font, _ in shares(disc, screens)]


def shared_fonts(disc, screens, out):
    """Expected Writes of the [insert.share] tables: a descriptor of an English font gets the size, character table and
    cels of the font that was extended (`out` = the writes that already move that one) and its own new palette."""
    found = []
    for block, font, config in shares(disc, screens):
        at, source = block.address - blocks.EXE_BASE + 4, font.address - blocks.EXE_BASE + 4
        words = bytearray(disc.exe[source:source + 12])         # size, character table, cels
        for w in out:
            if w['file'] == EXE and source <= w['offset'] < source + 12:
                words[w['offset'] - source:w['offset'] - source + 4] = w['data']
        found.append(direct_write(EXE, at, disc.exe[at:at + 12], bytes(words)))
        start, chunk = config['palette_offset'], disc.chunk(block.chunk)
        found.append(direct_write('FMM_DATA.DAT', disc.spans[block.chunk][0] + start, chunk[start:start + 32],
                                  b''.join(c.to_bytes(2, 'big') for c in config['palette'])))
    return found


def moved_columns(exe, streams, screens):
    """Expected Writes of the column tables in [[insert.right]]: a map that became narrower starts further right."""
    widths = {}
    for block, _, maps in streams:
        offset = min(block.maps)
        widths[block.address] = block.maps[offset].raw[1] - maps[offset][1]
    out = []
    for data in screens.values():
        for table in data['insert'].get('right', []):
            at, pairs = table['columns'] - blocks.EXE_BASE, table['screen'] - blocks.EXE_BASE
            old = exe[at:at + table['count']]
            new = bytes(c + widths.get(blocks.u32(exe, pairs + 8 * i), 0) for i, c in enumerate(old))
            if new != old:
                out.append(direct_write(EXE, at, old, new))
    return out


def writes(files, names=(), report=lambda text: None):
    """Every Expected Write of the inserted screens."""
    disc, work, out, screens = blocks.Disc(files), {}, [], load_screens(names)
    streams = [(b, *to_cells(b, images)) for b, images in changed_blocks(disc, screens)]
    for block, cels, maps, changes in extended_fonts(disc, screens):
        streams.append((block, cels, maps))
        out += [direct_write(*change) for change in changes]
    for block, cels, changes in redrawn_fonts(disc, screens):
        at = disc.spans[block.chunk][0] + block.cels.offset
        out.append(direct_write('FMM_DATA.DAT', at, block.cels.raw, cels))
        out += [direct_write(EXE, at, old, new) for at, old, new in changes]
    out += moved_columns(disc.exe, streams, screens)
    for block, cels, maps in streams:
        report(f'{block.id}: cels {block.size // 32} -> {len(cels) // 32}')
        work.setdefault(block.chunk, []).append((block, cels, maps))
    with open(BUDGET, 'rb') as f:
        sizes = [(b, len(c) // 32) for part in work.values() for b, c, _ in part]
        check_budget(disc.exe, sizes + shared_sizes(disc, screens, sizes), tomllib.load(f)['bank'])
    for chunk_id, entries in work.items():
        found, spare = store(disc, chunk_id, entries)
        report(f'chunk {chunk_id}: {spare} bytes free')
        out += found
    return out + shared_fonts(disc, screens, out)


def preview(files, names, folder):
    """PNG per changed map: original above Korean (grey levels, dot 0 dark blue)."""
    from PIL import Image
    os.makedirs(folder, exist_ok=True)

    def picture(image):
        img = Image.new('RGB', (len(image[0]), len(image)))
        img.putdata([(0, 0, 64) if v == 0 else (v * 17,) * 3 for row in image for v in row])
        return img
    for block, images in changed_blocks(blocks.Disc(files), load_screens(names)):
        for offset, (image, changed) in images.items():
            if changed:
                a, b = picture(block.image(offset)), picture(image)
                both = Image.new('RGB', (max(a.width, b.width), a.height + b.height + 2), (90, 0, 0))
                both.paste(a, (0, 0))
                both.paste(b, (0, a.height + 2))
                both.resize((both.width * 2, both.height * 2), Image.NEAREST).save(
                    os.path.join(folder, f'{block.chunk}_{block.cels.offset}_{offset}.png'))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--files', default=os.path.join(os.environ.get('FMM_WORK', 'work'), 'files'))
    ap.add_argument('--screen', action='append', default=[])
    ap.add_argument('--preview')
    a = ap.parse_args()
    files = blocks.load_files(a.files)
    if a.preview:
        preview(files, a.screen, a.preview)
    print(f'insert: {len(writes(files, a.screen, print))} writes')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, styled.RenderError) as e:
        sys.exit(f'insert: {e}')
