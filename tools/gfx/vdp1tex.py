#!/usr/bin/env python3
"""Lossless RGB555 VDP1 texture rectangles in a headerless byte stream.

Coordinates are byte offsets in the decompressed stream. VDP1 CMD SIZE and
CMDSRCA, which define the rectangles, live in the drawing commands/model data;
they are not embedded in the texture stream.
"""
import argparse
from pathlib import Path
import struct

from PIL import Image


def decode(raw, offset, width, height):
    """Return RGBA PNG pixels; alpha carries the original RGB555 top bit."""
    if width <= 0 or height <= 0 or offset < 0 or offset + width * height * 2 > len(raw):
        raise ValueError('texture rectangle outside stream')
    out = bytearray(width * height * 4)
    for i, (word,) in enumerate(struct.iter_unpack('>H', raw[offset:offset + width * height * 2])):
        p = i * 4
        out[p:p + 4] = bytes(((word & 31) * 255 // 31,
                              ((word >> 5) & 31) * 255 // 31,
                              ((word >> 10) & 31) * 255 // 31,
                              255 if word & 0x8000 else 0))
    return Image.frombytes('RGBA', (width, height), bytes(out))


def encode(image):
    """Pack an RGBA image, rejecting colors that cannot round-trip as RGB555."""
    if image.mode != 'RGBA':
        raise ValueError('PNG must be RGBA')
    out = bytearray()
    for r, g, b, a in image.get_flattened_data():
        channels = []
        for c in (r, g, b):
            v = (c * 31 + 127) // 255
            if v * 255 // 31 != c:
                raise ValueError('PNG contains a color outside RGB555 palette')
            channels.append(v)
        if a not in (0, 255):
            raise ValueError('PNG alpha must be 0 or 255')
        word = channels[0] | channels[1] << 5 | channels[2] << 10 | (0x8000 if a else 0)
        out.extend(struct.pack('>H', word))
    return bytes(out)


def replace(raw, offset, image):
    data = encode(image)
    if offset < 0 or offset + len(data) > len(raw):
        raise ValueError('texture rectangle outside stream')
    return raw[:offset] + data + raw[offset + len(data):]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=('unpack', 'repack'))
    ap.add_argument('--input', required=True, help='decompressed texture stream')
    ap.add_argument('--png', required=True)
    ap.add_argument('--offset', required=True, type=lambda s: int(s, 0))
    ap.add_argument('--width', type=int)
    ap.add_argument('--height', type=int)
    ap.add_argument('--output', help='repacked stream')
    a = ap.parse_args()
    raw = Path(a.input).read_bytes()
    if a.action == 'unpack':
        if a.width is None or a.height is None:
            ap.error('unpack needs --width and --height')
        decode(raw, a.offset, a.width, a.height).save(a.png)
    else:
        if not a.output:
            ap.error('repack needs --output')
        Path(a.output).write_bytes(replace(raw, a.offset, Image.open(a.png)))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as exc:
        raise SystemExit(f'vdp1tex: {exc}')
