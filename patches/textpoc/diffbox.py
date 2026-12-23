#!/usr/bin/env python3
"""TEMPORARY (P2 PoC): pixel difference of two same-size screenshots, limited to an allowed box.

usage: diffbox.py A.png B.png X Y W H
Prints the number of differing pixels inside and outside the box and the bounding box of all
differences. Exit 0 only when nothing differs outside the box."""
import sys

from PIL import Image


def main():
    a, b = (Image.open(p).convert('RGB') for p in sys.argv[1:3])
    x0, y0, w, h = map(int, sys.argv[3:7])
    if a.size != b.size:
        sys.exit(f'size differs {a.size} {b.size}')
    pa, pb = a.load(), b.load()
    inside = outside = 0
    box = None
    for y in range(a.size[1]):
        for x in range(a.size[0]):
            if pa[x, y] != pb[x, y]:
                if x0 <= x < x0 + w and y0 <= y < y0 + h:
                    inside += 1
                else:
                    outside += 1
                box = (min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)) if box else (x, y, x, y)
    print(f'inside {inside} outside {outside} bbox {box}')
    sys.exit(0 if outside == 0 else 1)


if __name__ == '__main__':
    main()
