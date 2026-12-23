#!/usr/bin/env python3
"""Draw a byte range as a grid of 8x8 cels in grey levels, to look for text by eye.

usage: cellsheet.py --input F [--offset N] [--length N] [--bpp 4|8] [--cols 32] [--scale 2] --out PNG

Dot value v is drawn as grey v * 255 / (2**bpp - 1); cel k sits at column k % cols, row k // cols.
Trailing bytes that do not make a whole cel are ignored."""
import argparse
import sys

from PIL import Image

import vdp2


def sheet(data, bpp, cols):
    """Greyscale image of every whole cel in data."""
    size = 8 * bpp
    cells = vdp2.decode_cells(data[:len(data) // size * size], bpp)
    top = (1 << bpp) - 1
    rows = max(1, (len(cells) + cols - 1) // cols)
    img = Image.new('L', (cols * 8, rows * 8))
    px = img.load()
    for k, c in enumerate(cells):
        x0, y0 = k % cols * 8, k // cols * 8
        for i, v in enumerate(c):
            px[x0 + i % 8, y0 + i // 8] = v * 255 // top
    return img


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--input', required=True)
    p.add_argument('--offset', type=lambda s: int(s, 0), default=0)
    p.add_argument('--length', type=lambda s: int(s, 0))
    p.add_argument('--bpp', type=int, choices=(4, 8), default=4)
    p.add_argument('--cols', type=int, default=32)
    p.add_argument('--scale', type=int, default=2)
    p.add_argument('--out', required=True)
    a = p.parse_args()
    with open(a.input, 'rb') as f:
        data = f.read()[a.offset:]
    if a.length is not None:
        data = data[:a.length]
    if len(data) < 8 * a.bpp:
        print('cellsheet: range holds no whole cel', file=sys.stderr)
        return 1
    img = sheet(data, a.bpp, a.cols)
    img.resize((img.width * a.scale, img.height * a.scale), Image.NEAREST).save(a.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
