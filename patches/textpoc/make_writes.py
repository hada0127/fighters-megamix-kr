#!/usr/bin/env python3
"""TEMPORARY (P2 PoC, delete when T3/T4 replace it): put a Korean test word on one mode-select item.

usage: make_writes.py --work WORK --font FONT.ttc [--font-index 1] [--size 26] [--text 대전]
                      [--out patches/textpoc/writes.toml]

The mode-select items (chunk 341) are VDP2 4bpp cels in stream 341@9124 (loaded to VRAM char 0xC0)
plus one map stream per item: {u16 w, u16 h, w*h u16 cel index relative to 0xC0, 0 = blank}.
"VS MODE" is map 341@14876. Selected/unselected is a palette swap on the same cels (pattern-name
palette 2/3), so new cels show in both states with the item's own gradient indices.

Rules (only cels and map of this one item change; nothing else on screen may change):
- swoosh = map cells equal in value and position in all five big item maps; kept unchanged;
- every other cell of the item is rebuilt: left of column 9, pixels that all 5 items
  agree on are kept (swoosh parts inside first-letter cells), then the Korean word is drawn (gradient fill 2..7 by row,
  outline 8, as measured on the original letters);
- rebuilt non-empty cells go into cels used by no other item map (the old VS-only cels).
The font file is a local file and is never committed; the output writes.toml is git-ignored."""
import argparse
import hashlib
import os
import struct
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools', 'gfx'))
import vdp2  # noqa: E402

CEL = (341, 9124)
ITEMS = (14390, 14584, 14876, 15078, 15432)   # 1P, SURVIVAL, VS, TEAM BATTLE, TRAINING
OTHER_MAPS = (15738, 15890)                    # Records, Options
TARGET = 14876
TEXT_TOP, TEXT_LEFT = 16, 3 * 8 + 2            # dots inside the item map (letters span y 16..40)
REMNANT_COLS, MIN_PART = 9, 16                 # swoosh parts are left of col 9; "MODE" starts at col 10
FILL = (2, 3, 4, 5, 6, 7)                      # gradient indices top -> bottom
OUTLINE = 8


def read_map(work, offset):
    with open(os.path.join(work, 'fmm', f'341_{offset:06d}.raw'), 'rb') as f:
        d = f.read()
    w, h = struct.unpack_from('>HH', d)
    return w, h, list(struct.unpack_from(f'>{w * h}H', d, 4)), d


def item_pixels(w, h, mp, cells):
    """Dot indices of a whole item map, [y][x]."""
    return [[cells[mp[(y // 8) * w + x // 8]][(y % 8) * 8 + x % 8] if mp[(y // 8) * w + x // 8] else 0
             for x in range(w * 8)] for y in range(h * 8)]


def korean_mask(text, font, index, size, w, h):
    img = Image.new('1', (w, h))
    d = ImageDraw.Draw(img)
    d.fontmode = '1'
    f = ImageFont.truetype(font, size, index=index)
    left, top, _, _ = d.textbbox((0, 0), text, font=f)
    d.text((TEXT_LEFT - left, TEXT_TOP - top), text, font=f, fill=1)
    px = img.load()
    return [[px[x, y] for x in range(w)] for y in range(h)]


def build(work, font, index, size, text):
    with open(os.path.join(work, 'fmm', f'341_{CEL[1]:06d}.raw'), 'rb') as f:
        cel_raw = f.read()
    cells = vdp2.decode_cells(cel_raw, 4)
    maps = {o: read_map(work, o) for o in ITEMS + OTHER_MAPS}
    w, h, target, map_raw = maps[TARGET]
    others = {v for o, (_, _, mp, _) in maps.items() if o != TARGET for v in mp}
    free = sorted({v for v in target if v and v not in others})

    def at(o, cy, cx):
        wo, ho, mp, _ = maps[o]
        return mp[cy * wo + cx] if cx < wo and cy < ho else 0
    swoosh = {i for i, v in enumerate(target) if v and all(at(o, *divmod(i, w)) == v for o in ITEMS)}

    # Swoosh parts inside first-letter cells: pixels all five items agree on, left of "MODE",
    # in connected groups of at least MIN_PART dots (drops letter serifs that happen to coincide).
    pix = {o: item_pixels(*maps[o][:3], cells) for o in ITEMS}
    agree = {(x, y) for y in range(h * 8) for x in range(REMNANT_COLS * 8)
             if pix[TARGET][y][x] and all(x < maps[o][0] * 8 and pix[o][y][x] == pix[TARGET][y][x] for o in ITEMS)}
    keep, seen = set(), set()
    for p in agree:
        if p in seen:
            continue
        group, todo = [], [p]
        seen.add(p)
        while todo:
            x, y = todo.pop()
            group.append((x, y))
            for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if q in agree and q not in seen:
                    seen.add(q)
                    todo.append(q)
        if len(group) >= MIN_PART:
            keep.update(group)
    base = [[pix[TARGET][y][x] if (y // 8) * w + x // 8 in swoosh or (x, y) in keep else 0
             for x in range(w * 8)] for y in range(h * 8)]

    mask = korean_mask(text, font, index, size, w * 8, h * 8)
    rows = [y for y in range(h * 8) if any(mask[y])]
    if not rows:
        raise ValueError('text rendered empty')
    top, bottom = rows[0], rows[-1]
    for y in range(h * 8):
        for x in range(w * 8):
            if mask[y][x]:
                base[y][x] = FILL[min(len(FILL) - 1, (y - top) * len(FILL) // (bottom - top + 1))]
            elif any(mask[yy][xx] for yy in range(max(0, y - 1), min(h * 8, y + 2))
                     for xx in range(max(0, x - 1), min(w * 8, x + 2))):
                base[y][x] = OUTLINE

    new_map, assigned, writes = [], {}, []
    for i, v in enumerate(target):
        cy, cx = divmod(i, w)
        if i in swoosh:
            if any(mask[cy * 8 + y][cx * 8 + x] for y in range(8) for x in range(8)):
                raise ValueError('text overlaps a shared swoosh cell')
            new_map.append(v)
            continue
        cell = [base[cy * 8 + y][cx * 8 + x] for y in range(8) for x in range(8)]
        if not any(cell):
            new_map.append(0)
            continue
        key = tuple(cell)
        if key not in assigned:
            if len(assigned) == len(free):
                raise ValueError(f'needs more than the {len(free)} item-only cels (size {size})')
            assigned[key] = free[len(assigned)]
        new_map.append(assigned[key])
    for key, slot in sorted(assigned.items(), key=lambda t: t[1]):
        data = vdp2.encode_cells([list(key)], 4)
        old = cel_raw[slot * 32:slot * 32 + 32]
        if data != old:
            writes.append(('FMM:341:9124', slot * 32, old, data, f'cel 0x{slot + 0xC0:03X}'))
    body = b''.join(struct.pack('>H', v) for v in new_map)
    writes.append((f'FMM:341:{TARGET}', 4, map_raw[4:], body, 'VS MODE item map'))
    return writes, len(assigned), len(free), base


def to_toml(writes, text):
    out = ['# GENERATED by patches/textpoc/make_writes.py - TEMPORARY P2 PoC, do not commit.',
           f'# Korean test word {text!r} on the mode-select "VS MODE" item.', '']
    for file, offset, old, data, note in writes:
        out += ['[[write]]', 'writer = "textpoc"', f'file = "{file}"', f'offset = {offset}',
                f'expect_sha256 = "{hashlib.sha256(old).hexdigest()}"  # {note}', f'data = "{data.hex()}"', '']
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser(description='TEMPORARY P2 PoC: Korean test word on mode select.')
    ap.add_argument('--work', default=os.environ.get('FMM_WORK', 'work'))
    ap.add_argument('--font', required=True)
    ap.add_argument('--font-index', type=int, default=1)
    ap.add_argument('--size', type=int, default=26)
    ap.add_argument('--text', default='대전')
    ap.add_argument('--preview', help='optional PNG of the rebuilt item (index -> grey, 4x)')
    ap.add_argument('--out', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'writes.toml'))
    a = ap.parse_args()
    writes, used, free, base = build(a.work, a.font, a.font_index, a.size, a.text)
    if a.preview:
        grey = [(0, 0, 0)] + [(255 - 16 * i,) * 3 for i in range(1, 16)]
        img = Image.new('RGB', (len(base[0]), len(base)))
        img.putdata([grey[v] for row in base for v in row])
        img.resize((img.width * 4, img.height * 4), Image.NEAREST).save(a.preview)
    with open(a.out, 'w') as f:
        f.write(to_toml(writes, a.text))
    print(f'writes {len(writes)} cels used {used}/{free} -> {a.out}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as e:
        sys.exit(f'textpoc: {e}')
