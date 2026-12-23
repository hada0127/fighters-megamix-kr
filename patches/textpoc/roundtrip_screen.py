#!/usr/bin/env python3
"""TEMPORARY (P2 PoC evidence, done criterion 1): rebuild a menu screen from FMM streams with tools/gfx/vdp2.py.

usage: roundtrip_screen.py --state S --shot NEXT_FRAME.png --work W --chunks 341 [342 ..] [--text-layers 2 3]

1. Every decompressed stream of the given chunks that lies whole in VDP2 VRAM is decoded to cels and
   encoded again (4 bpp, and 8 bpp when the length is whole 8 bpp cels); the bytes must be identical, and the re-encoded bytes are written
   back into a copy of VRAM.
2. Every enabled NBG is rendered from that VRAM; a dot counts for a layer where it is the highest-priority
   opaque layer (sprites are not drawn, the menus have none).
3. Each layer's visible dots are compared with the runner screenshot of the frame after the savestate,
   searching the screen placement (dx 0..16, dy 0..32). Exit 0 when every --text-layers dot matches."""
import argparse
import glob
import os
import sys

from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools', 'gfx'))
import vdp2  # noqa: E402


def placed_streams(vram, work, chunks):
    """[(name, vram offset, bytes)] for streams found whole in VRAM."""
    out = []
    for c in chunks:
        for path in sorted(glob.glob(os.path.join(work, 'fmm', f'{c:03d}_*.raw'))):
            with open(path, 'rb') as f:
                raw = f.read()
            if len(raw) < 64 or len(raw) % 32 or len(set(raw)) < 3:
                continue
            at = vram.find(raw)
            if at >= 0:
                out.append((os.path.basename(path)[:-4], at, raw))
    return out


def visible(state, layers):
    """{n: set of (x, y)} where NBG n is the top opaque layer."""
    regs = state['regs']
    order = sorted(((vdp2.layer_config(regs, n)['priority'], -n, n) for n in layers), reverse=True)
    order = [n for p, _, n in order if p > 0]
    out = {n: set() for n in layers}
    for y, row in enumerate(next(iter(layers.values()))):
        for x in range(len(row)):
            for n in order:
                if layers[n][y][x] is not None:
                    out[n].add((x, y))
                    break
    return out


def best_match(rows, dots, shot):
    """(equal, dx, dy) of the placement with most equal dots."""
    px = shot.load()
    w, h = shot.size
    best = (-1, 0, 0)
    sample = sorted(dots)[::max(1, len(dots) // 4000)]
    for dy in range(33):
        for dx in range(17):
            eq = sum(1 for x, y in sample if x + dx < w and y + dy < h and
                     px[x + dx, y + dy] == vdp2.rgb8(rows[y][x]))
            best = max(best, (eq, dx, dy))
    _, dx, dy = best
    eq = sum(1 for x, y in dots if x + dx < w and y + dy < h and px[x + dx, y + dy] == vdp2.rgb8(rows[y][x]))
    inside = sum(1 for x, y in dots if x + dx < w and y + dy < h)
    return eq, inside, dx, dy


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state', required=True)
    ap.add_argument('--shot', required=True)
    ap.add_argument('--work', default=os.environ.get('FMM_WORK', 'work'))
    ap.add_argument('--chunks', type=int, nargs='+', required=True)
    ap.add_argument('--text-layers', type=int, nargs='+', default=[2])
    a = ap.parse_args()
    state = vdp2.load_state(a.state)
    vram = bytearray(state['vram'])
    for name, at, raw in placed_streams(bytes(vram), a.work, a.chunks):
        for bpp in (4, 8) if len(raw) % 64 == 0 else (4,):
            if vdp2.encode_cells(vdp2.decode_cells(raw, bpp), bpp) != raw:
                sys.exit(f'roundtrip differs: {name} {bpp}bpp')
        vram[at:at + len(raw)] = vdp2.encode_cells(vdp2.decode_cells(raw, 4), 4)
        print(f'stream {name} {len(raw)} bytes at VRAM {at:#07x} roundtrip identical')
    state['vram'] = bytes(vram)
    layers = {n: vdp2.render_layer(state, n) for n in vdp2.enabled_layers(state['regs'])}
    vis = visible(state, layers)
    shot = Image.open(a.shot).convert('RGB')
    ok = True
    for n, dots in sorted(vis.items()):
        if not dots:
            print(f'NBG{n} not visible')
            continue
        eq, inside, dx, dy = best_match(layers[n], dots, shot)
        print(f'NBG{n} visible {inside} equal {eq} differ {inside - eq} at dx {dx} dy {dy}')
        if n in a.text_layers and eq != inside:
            ok = False
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
