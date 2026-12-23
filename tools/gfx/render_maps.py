#!/usr/bin/env python3
"""Draw every map stream listed by descriptors.py with its descriptor's cels (4bpp, grey levels), for transcription.

usage: render_maps.py --files DIR --descriptors CSV --out DIR [--scale 2]

One PNG per map with a {w, h} header: <src chunk>_<src offset>_<map chunk>_<map offset>.png.
A descriptor whose maps are headerless (size set by code) gets its cels drawn as a 32-column sheet instead:
<src chunk>_<src offset>_cels.png. Cel number = map value & 0x3FF, bit 10 = h flip, bit 11 = v flip, bits 12-15 = palette (ignored);
dot 0 is drawn dark blue so empty cels stand out."""
import argparse
import csv
import os
import struct
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
import cellsheet  # noqa: E402
import descriptors  # noqa: E402
import vdp2  # noqa: E402


def cel_bytes(chunks, spans, chunk, offset, size):
    kind, data = descriptors.stream_at(chunks[chunk], spans[chunk], offset)
    return data[:size]


def draw_map(cels, w, h, vals):
    """RGB image of a w x h map."""
    img = Image.new('RGB', (w * 8, h * 8))
    px = img.load()
    for k, v in enumerate(vals):
        c = cels[v & 0x3FF] if (v & 0x3FF) < len(cels) else [15] * 64
        x0, y0 = k % w * 8, k // w * 8
        for i, d in enumerate(c):
            x, y = i % 8, i // 8
            if v & 0x400:
                x = 7 - x
            if v & 0x800:
                y = 7 - y
            px[x0 + x, y0 + y] = (0, 0, 64) if d == 0 else (d * 17,) * 3
    return img


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--files', required=True)
    p.add_argument('--descriptors', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--scale', type=int, default=2)
    a = p.parse_args()
    _, chunks = descriptors.load_chunks(a.files)
    spans = {c: descriptors.gzip_spans(d) if c != 'exe' else {} for c, d in chunks.items()}
    os.makedirs(a.out, exist_ok=True)
    images = 0
    with open(a.descriptors) as f:
        rows = [r for r in csv.DictReader(f) if r['src_chunk'].isdigit() or r['src_chunk'] == 'exe']
    for r in rows:
        c = int(r['src_chunk']) if r['src_chunk'].isdigit() else 'exe'
        off, size = int(r['src_offset']), int(r['size'])
        data = cel_bytes(chunks, spans, c, off, size)
        data = data[:len(data) // 32 * 32]
        cels = vdp2.decode_cells(data, 4)
        headerless = False
        for m in filter(None, r['maps'].split(';')):
            if m.endswith(':0:0'):
                headerless = True
                continue
            mc, mo, w, h = m.split(':')
            mc, mo, w, h = (int(mc) if mc.isdigit() else mc), int(mo), int(w), int(h)
            _, mdata = descriptors.stream_at(chunks[mc], spans[mc], mo)
            vals = struct.unpack_from(f'>{w * h}H', mdata, 4)
            img = draw_map(cels, w, h, vals)
            img.resize((img.width * a.scale, img.height * a.scale), Image.NEAREST).save(
                os.path.join(a.out, f'{c}_{off}_{mc}_{mo}.png'))
            images += 1
        if headerless or not r['maps']:
            img = cellsheet.sheet(data, 4, 32)
            img.resize((img.width * a.scale, img.height * a.scale), Image.NEAREST).save(
                os.path.join(a.out, f'{c}_{off}_cels.png'))
            images += 1
    print(f'images {images}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
