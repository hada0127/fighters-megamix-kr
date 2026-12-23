#!/usr/bin/env python3
"""Draw the sprites referenced by the VDP1 command table of a savestate (grey levels), to find VDP1-drawn text.

usage: vdp1sprites.py --state S --out DIR [--min-area 64]

Walks the command table from VRAM 0 (32-byte commands, CMDLINK jumps, end bit 0x8000 of CMDCTRL; VDP1
manual). For every textured command (normal / scaled / distorted sprite, CMDCTRL low 4 bits 0, 1, 2) it reads
CMDSRCA (x8), CMDSIZE (width x8, height) and the colour mode (CMDPMOD bits 3-5) and writes each distinct
(source, size, mode) once as <source>_<w>x<h>_m<mode>.png. 4/8 bpp dots are drawn as grey levels, RGB555
as colour; polygons and lines are skipped. Prints one line per sprite: source, size, mode, count of uses,
first screen position (CMDXA, CMDYA)."""
import argparse
import os
import struct
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from provenance import section  # noqa: E402

BPP = {0: 4, 1: 4, 2: 8, 3: 8, 4: 8, 5: 16}


def commands(vram):
    """Yield (address, CMDCTRL, CMDPMOD, CMDSRCA, CMDSIZE, x, y) of the textured commands in table order."""
    a, seen = 0, set()
    while a not in seen and a + 32 <= len(vram):
        seen.add(a)
        ctrl, link, pmod, colr, srca, size, xa, ya = struct.unpack_from('>8H', vram, a)
        if ctrl & 0x8000:
            return
        if not ctrl & 0x4000 and ctrl & 0xF in (0, 1, 2):
            yield a, ctrl, pmod, srca, size, (xa ^ 0x8000) - 0x8000, (ya ^ 0x8000) - 0x8000
        jump = ctrl >> 12 & 3
        a = link * 8 if jump in (1, 2) else a + 32


def draw(vram, src, w, h, mode):
    bpp = BPP.get(mode, 4)
    img = Image.new('RGB', (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            if bpp == 16:
                v = struct.unpack_from('>H', vram, (src + 2 * (y * w + x)) & 0x7FFFF)[0]
                px[x, y] = ((v & 31) << 3, (v >> 5 & 31) << 3, (v >> 10 & 31) << 3)
            elif bpp == 8:
                v = vram[(src + y * w + x) & 0x7FFFF]
                px[x, y] = (v,) * 3
            else:
                b = vram[(src + (y * w + x) // 2) & 0x7FFFF]
                v = b >> 4 if x % 2 == 0 else b & 15
                px[x, y] = (v * 17,) * 3
    return img


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--state', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--min-area', type=int, default=64)
    a = ap.parse_args()
    vram = section(a.state, b'VDP1', b'VRAM')
    os.makedirs(a.out, exist_ok=True)
    sprites = {}
    for _, ctrl, pmod, srca, size, x, y in commands(vram):
        w, h, mode = (size >> 8 & 0x3F) * 8, size & 0xFF, pmod >> 3 & 7
        if w * h < a.min_area:
            continue
        key = (srca * 8, w, h, mode)
        sprites.setdefault(key, [0, (x, y)])[0] += 1
    for (src, w, h, mode), (n, pos) in sorted(sprites.items()):
        draw(vram, src, w, h, mode).save(os.path.join(a.out, f'{src:05x}_{w}x{h}_m{mode}.png'))
        print(f'{src:#07x} {w}x{h} mode {mode} uses {n} at {pos}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
