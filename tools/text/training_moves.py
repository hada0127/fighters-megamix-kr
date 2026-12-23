"""Korean move names and conditions of the training mode -> Expected Writes, for the 22 characters with game lists.

The game holds every name and every condition as a map of 8x8 cels (docs/qa/P3.md section 2): one raw cel list and one
fixed-size map per move, drawn in the list window, next to the fighter and above the input. Only these pictures and
the descriptors that point at them change; listed moves, inputs and the records that success is tested against stay.

Room: the cels and the maps of the listed moves use the bytes that the original ones used, up to the next sector. The
sectors behind belong to the pause command list (tools/pausecmd/mkwrites.py). VRAM: a character gets no more cels than
its original list. To stay inside both, every text starts 2, 3 or 4 dots from the left (as the original ones do),
whichever shares most cels with the other texts."""
import collections
import os
import re
import struct
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path[:0] = [os.path.join(ROOT, 'tools', d) for d in ('text', 'pausecmd')]
import insert  # noqa: E402
import lists  # noqa: E402
import movelist  # noqa: E402
from blocks import CELL, EXE, EXE_BASE, archive, vdp2  # noqa: E402

DESCRIPTORS = 0x06084264                # 44 x {maps, id, cel bytes, address of maps, cels}: 22 names, 22 conditions
PARTS = (('names', 'ko_name', 48, 0), ('conds', 'condition_ko', 64, 22))    # part, CSV column, map width, descriptor
ROWS = 3                                # cel rows of a map
LEFTS, TOP = (3, 2, 4), 2               # first fill dot
PASSES = 3
TEXT_COLOURS = 2                        # higher dot values are input icons
ICONS, ICON_GAP = re.compile(' *[←↑→↓↖↗↘↙].*'), 6      # an input quoted in a condition keeps the original icons


def text_dots(text):
    """{(x, y): dot} of a text whose fill starts at (0, TOP)."""
    return {(x, y + TOP): v for (x, y), v in insert.painted(text, 'movename', 1)[0].items() if v} if text else {}


def cells(dots, left, width):
    """{map position: 64 dots} of the cels that a text covers when it starts at `left`."""
    out = {}
    for (x, y), v in dots.items():
        x += left
        if not (0 <= x < width * CELL and 0 <= y < ROWS * CELL):
            raise ValueError(f'dot {x},{y} outside the {width}x{ROWS} map')
        out.setdefault(y // CELL * width + x // CELL, [0] * CELL * CELL)[y % CELL * CELL + x % CELL] = v
    return {at: tuple(cel) for at, cel in out.items()}


def fitted(pictures, width):
    """[{map position: cel}] per picture, each at the start column that adds the fewest cels to the others."""
    keys = [tuple(sorted(p.items())) for p in pictures]
    places = {k: [cells(p, left, width) for left in LEFTS] for k, p in dict(zip(keys, pictures)).items()}
    chosen = {k: options[0] for k, options in places.items()}
    used = collections.Counter(c for place in chosen.values() for c in set(place.values()))
    for _ in range(PASSES):
        for key, options in places.items():
            used.subtract(set(chosen[key].values()))
            chosen[key] = min(options, key=lambda place: sum(used[c] <= 0 for c in set(place.values())))
            used.update(set(chosen[key].values()))
    return [chosen[k] for k in keys]


def packed(placed, width):
    """(cel bytes, map bytes) of placed pictures; cel 0 is empty."""
    index, maps = {(0,) * CELL * CELL: 0}, []
    for place in placed:
        entries = [0] * (width * ROWS)
        for at, cel in sorted(place.items()):
            entries[at] = index.setdefault(cel, len(index))
        maps += entries
    return vdp2.encode_cells(list(map(list, index)), 4), struct.pack(f'>{len(maps)}H', *maps)


def original_icons(chunk, part, width, move):
    """{(x, y): dot} of the input icons inside an original picture, the first column at x = 0."""
    entries = struct.unpack_from(f'>{width * ROWS}H', chunk, part['maps'] + 2 * width * ROWS * move)
    dots = {}
    for i, entry in enumerate(entries):
        for n, v in enumerate(vdp2.decode_cells(chunk[part['tiles'] + 32 * entry:][:32], 4)[0]):
            if v:
                dots[i % width * CELL + n % CELL, i // width * CELL + n // CELL] = v
    columns = {x for x, _ in dots}
    left = min(x for (x, _), v in dots.items() if v > TEXT_COLOURS)
    while left - 1 in columns:                          # the outline of the first icon
        left -= 1
    return {(x - left, y): v for (x, y), v in dots.items() if x >= left}


def pictures(rows, column, chunk, part, width):
    """{(x, y): dot} of every move's Korean text."""
    out = []
    for move, row in enumerate(rows):
        dots = text_dots(ICONS.sub('', row[column]))
        if ICONS.search(row[column]):
            start = max(x for x, _ in dots) + ICON_GAP
            dots |= {(x + start, y): v for (x, y), v in original_icons(chunk, part, width, move).items()}
        out.append(dots)
    return out


def lists_of(files):
    """[(facts of movelist.character(), {part: (cel bytes, map bytes, map width)})] of the 22 Korean lists."""
    out = []
    for char, name in enumerate(movelist.FIGHTERS):
        game = movelist.character(files[EXE], files['FMM_DATA.DAT'], char)
        if game['chunk'] is None:
            continue
        rows = insert.read_csv(os.path.join(ROOT, 'text', 'movelist', lists.slug(name) + '.csv'))
        if [bytes.fromhex(r['input']) for r in rows] != game['inputs']:
            raise ValueError(f'{name}: the CSV does not list the moves of the game')
        built = {}
        for part, column, width, _ in PARTS:
            placed = fitted(pictures(rows, column, game['data'], game[part], width), width)
            built[part] = *packed(placed, width), width
        out.append((game, built))
    return out


def list_writes(files, game, built):
    """Expected Writes of one character's list."""
    exe, chunk, out = files[EXE], game['data'], []
    start = archive.chunks(exe, files['FMM_DATA.DAT'])[game['chunk']][0]
    for name, _, _, first in PARTS:
        cels, maps, _ = built[name]
        at, used = game[name]['tiles'], game[name]['maps'] + len(maps)
        room = -(-used // movelist.SECTOR) * movelist.SECTOR - at
        data = cels + maps
        if len(data) > room:
            raise ValueError(f"{game['name']} {name}: {len(data)} bytes for {room} bytes of room")
        out.append(insert.direct_write('FMM_DATA.DAT', start + at, chunk[at:at + len(data)], data))
        descriptor = DESCRIPTORS + 20 * (game['rec1'] + first) - EXE_BASE
        for field, value in ((0, movelist.LOAD + at + len(cels)), (8, len(cels))):
            old = exe[descriptor + field:descriptor + field + 4]
            out.append(insert.direct_write(EXE, descriptor + field, old, value.to_bytes(4, 'big')))
    before, after = (sum(n) for n in zip(*((game[p]['tile_bytes'], len(built[p][0])) for p in built)))
    if after > before:
        raise ValueError(f"{game['name']}: {after} cel bytes, the original list has {before}")
    return out


def writes(files):
    """Expected Writes of all 22 lists."""
    return [w for game, built in lists_of(files) for w in list_writes(files, game, built)]
