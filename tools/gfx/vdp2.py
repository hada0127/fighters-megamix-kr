#!/usr/bin/env python3
"""VDP2 cel (8x8 character) codec and NBG (cell mode) renderer for Saturn VRAM dumps.

usage:
  vdp2.py render --state S --out DIR        every enabled NBG and their composite as PNG
                                            (VDP2 coordinates, transparent = alpha 0) + layers.json
  vdp2.py roundtrip --input F --bpp 4|8     decode the cel data to pixels, encode again, compare bytes
  vdp2.py usage --state S                   per NBG: cels used / reachable by the pattern names / free VRAM

Data model (VDP2 manual / mednafen): VRAM and CRAM are big-endian 16-bit memories; a mednafen
savestate stores them (and the 256 register words "RawRegs") as little-endian u16 arrays.
Only what the menus use is supported: cell-mode NBG0-3, 1/2-word pattern names, 1x1/2x2 characters,
4/8 bpp, plane sizes 1x1/2x1/2x2, scroll + zoom, CRAM modes 0/1. Bitmap layers, rotation (RBG),
line/cell scroll, windows, colour calculation and sprites are rejected or ignored (see render_layer()).
Measured against the core (P2): 4 bpp layers match screenshots dot for dot; in 704-dot modes the core shows
8 bpp layers 8 dots left of where this renderer puts them (not modelled; cause not established)."""
import argparse
import json
import os
import struct
import sys

VRAM_MASK = 0x7FFFF
CELL = 8

# Register word indices (address 0x25F80000 + 2 * index).
TVMD, BGON, CHCTLA, CHCTLB = 0x00, 0x10, 0x14, 0x15
PNCN0, PLSZ, MPOFN, MPABN0 = 0x18, 0x1D, 0x1E, 0x20
SCROLL = (0x38, 0x40)          # NBG0/1: SCXIN SCXDN SCYIN SCYDN ZMXIN ZMXDN ZMYIN ZMYDN
SCROLL23 = (0x48, 0x4A)        # NBG2/3: SCXN SCYN (integer only, no zoom)
RAMCTL, CRAOFA, PRINA = 0x07, 0x72, 0x7C


def load_state(path):
    """{'regs': [256 int], 'vram': bytes, 'cram': bytes} from a mednafen savestate (hardware byte order)."""
    with open(path, 'rb') as f:
        b = f.read()
    p, vdp2 = 32, None
    while p + 36 <= len(b):
        name = b[p:p + 32].split(b'\0')[0]
        size = struct.unpack_from('<I', b, p + 32)[0]
        p += 36
        if name == b'VDP2':
            vdp2, end = {}, p + size
            while p < end:
                n = b[p]
                key = b[p + 1:p + 1 + n]
                sz = struct.unpack_from('<I', b, p + 1 + n)[0]
                vdp2[key] = b[p + 5 + n:p + 5 + n + sz]
                p += 5 + n + sz
            break
        p += size
    if not vdp2:
        raise ValueError(f'no VDP2 section in {path}')

    def swap(d):
        return b''.join(d[i + 1:i + 2] + d[i:i + 1] for i in range(0, len(d), 2))
    return {'regs': list(struct.unpack('<256H', vdp2[b'RawRegs'])),
            'vram': swap(vdp2[b'VRAM']), 'cram': swap(vdp2[b'CRAM'])}


def decode_cells(data, bpp):
    """Cel bytes -> list of cells, each a list of 64 dot values (row-major)."""
    size = CELL * CELL * bpp // 8
    if bpp not in (4, 8) or len(data) % size:
        raise ValueError(f'cel data length {len(data)} is not whole {bpp}bpp cells')
    cells = []
    for o in range(0, len(data), size):
        c = data[o:o + size]
        cells.append([v for b in c for v in (b >> 4, b & 15)] if bpp == 4 else list(c))
    return cells


def encode_cells(cells, bpp):
    """Inverse of decode_cells."""
    out = bytearray()
    for c in cells:
        if len(c) != 64 or any(not 0 <= v < (1 << bpp) for v in c):
            raise ValueError(f'cell is not 64 dots of {bpp} bits')
        out += bytes(c[i] << 4 | c[i + 1] for i in range(0, 64, 2)) if bpp == 4 else bytes(c)
    return bytes(out)


def layer_config(regs, n):
    """Static description of NBG n from the registers."""
    ch = regs[CHCTLA] >> (8 * n) & 0xFF if n < 2 else regs[CHCTLB] >> (4 * (n - 2)) & 0xF
    if n < 2 and ch & 2:
        raise ValueError(f'NBG{n} is a bitmap layer (unsupported)')
    colours = (ch >> 4 & 7) if n == 0 else (ch >> 4 & 3) if n == 1 else (ch >> 1 & 1)
    if colours > 1:
        raise ValueError(f'NBG{n} colour mode {colours} unsupported (only 16/256 colours)')
    pncn = regs[PNCN0 + n]
    return {
        'bpp': 8 if colours else 4,
        'char2x2': bool(ch & 1),
        'pn_words': 1 if pncn & 0x8000 else 2,
        'aux': pncn >> 14 & 1,
        'supp_char': pncn & 0x1F,
        'supp_pal': pncn >> 5 & 7,
        'plane': regs[PLSZ] >> (2 * n) & 3,
        'map': [(regs[MPOFN] >> (4 * n) & 7) << 6 | regs[MPABN0 + 2 * n + i // 2] >> (8 * (i % 2)) & 0x3F
                for i in range(4)],
        'craof': regs[CRAOFA] >> (4 * n) & 7,
        'priority': regs[PRINA + n // 2] >> (8 * (n % 2)) & 7,
        'transparent_zero': not regs[BGON] >> (8 + n) & 1,
    }


def pattern(cfg, vram, addr):
    """(char number, palette number, hflip, vflip) of the pattern name at addr."""
    if cfg['pn_words'] == 2:
        w = struct.unpack_from('>I', vram, addr & VRAM_MASK)[0]
        pal = w >> 16 & (0x70 if cfg['bpp'] == 8 else 0x7F)
        return w & 0x7FFF, pal, w >> 30 & 1, w >> 31 & 1
    w = struct.unpack_from('>H', vram, addr & VRAM_MASK)[0]
    s = cfg['supp_char']
    if cfg['bpp'] == 8:
        pal = (w >> 12 & 7) << 4
    else:
        pal = (w >> 12 & 0xF) | cfg['supp_pal'] << 4
    if cfg['aux']:
        hf = vf = 0
        cn = ((w & 0xFFF) << 2 | (s >> 4) << 14 | s & 3) if cfg['char2x2'] else (w & 0xFFF) | (s >> 2) << 12
    else:
        hf, vf = w >> 10 & 1, w >> 11 & 1
        cn = ((w & 0x3FF) << 2 | (s >> 2) << 12 | s & 3) if cfg['char2x2'] else (w & 0x3FF) | s << 10
    return cn, pal, hf, vf


def page_geometry(cfg):
    """(page bytes, cells per page row): a page is always 512x512 dots."""
    cells = 32 if cfg['char2x2'] else 64
    return cells * cells * 2 * cfg['pn_words'], cells


def char_dot(cfg, vram, cn, x, y):
    """Dot value at (x, y) inside character cn (x, y < 8, or < 16 for 2x2 characters)."""
    unit = 1 if cfg['bpp'] == 4 else 2           # character number unit = 0x20 bytes
    if cfg['char2x2']:
        cn += ((y >> 3) * 2 + (x >> 3)) * unit
        x, y = x & 7, y & 7
    i = y * 8 + x
    addr = cn * 0x20
    if cfg['bpp'] == 8:
        return vram[(addr + i) & VRAM_MASK]
    b = vram[(addr + i // 2) & VRAM_MASK]
    return b & 15 if i & 1 else b >> 4


def map_cell(cfg, vram, mx, my):
    """Pattern name address for map dot (mx, my) in the 2x2-plane scroll screen."""
    pw = 2 if cfg['plane'] & 1 else 1
    ph = 2 if cfg['plane'] & 2 else 1
    page_bytes, cells = page_geometry(cfg)
    plane_w, plane_h = 512 * pw, 512 * ph
    mx %= 2 * plane_w
    my %= 2 * plane_h
    plane = (mx // plane_w) + 2 * (my // plane_h)
    base = (cfg['map'][plane] & ~(pw * ph - 1)) * page_bytes
    px, py = mx % plane_w, my % plane_h
    page = (py // 512) * pw + (px // 512)
    csize = 16 if cfg['char2x2'] else 8
    cx, cy = (px % 512) // csize, (py % 512) // csize
    return base + page * page_bytes + (cy * cells + cx) * 2 * cfg['pn_words'], px % csize, py % csize


def colour(regs, cram, index):
    """RGB555 word at colour index (CRAM modes 0 and 1)."""
    mode = regs[RAMCTL] >> 12 & 3
    if mode > 1:
        raise ValueError('CRAM mode 2 (RGB888) unsupported')
    index &= 0x3FF if mode == 0 else 0x7FF
    return struct.unpack_from('>H', cram, index * 2)[0]


def screen_size(regs):
    """(width, height) of the VDP2 display area from TVMD."""
    w = (320, 352, 640, 704)[regs[TVMD] & 3]
    h = (224, 240, 256, 256)[regs[TVMD] >> 4 & 3]
    return w, h * 2 if regs[TVMD] >> 6 & 3 == 3 else h


def scroll(regs, n):
    """(x, y, zoom x, zoom y) as floats."""
    if n >= 2:
        r = SCROLL23[n - 2]
        return regs[r] & 0x7FF, regs[r + 1] & 0x7FF, 1.0, 1.0
    r = SCROLL[n]

    def fixed(i, int_bits):
        return (regs[r + i] & ((1 << int_bits) - 1)) + (regs[r + i + 1] >> 8) / 256
    return fixed(0, 11), fixed(2, 11), fixed(4, 3), fixed(6, 3)


def render_layer(state, n):
    """NBG n as rows of RGB555 words (None = transparent), in VDP2 display coordinates."""
    regs, vram, cram = state['regs'], state['vram'], state['cram']
    cfg = layer_config(regs, n)
    w, h = screen_size(regs)
    sx, sy, zx, zy = scroll(regs, n)
    base_colour = cfg['craof'] << 8
    rows = []
    for y in range(h):
        my = int(sy + y * zy)
        row = []
        for x in range(w):
            addr, dx, dy = map_cell(cfg, vram, int(sx + x * zx), my)
            cn, pal, hf, vf = pattern(cfg, vram, addr)
            size = 16 if cfg['char2x2'] else 8
            dot = char_dot(cfg, vram, cn, size - 1 - dx if hf else dx, size - 1 - dy if vf else dy)
            if dot == 0 and cfg['transparent_zero']:
                row.append(None)
            else:
                row.append(colour(regs, cram, base_colour + pal * 16 + dot))
        rows.append(row)
    return rows


def enabled_layers(regs):
    return [n for n in range(4) if regs[BGON] >> n & 1]


def composite(state, layers):
    """Highest-priority opaque NBG per dot over the back screen colour (sprites not included).
    layers: {n: rows}. Same priority: lower NBG number wins (VDP2 rule)."""
    regs = state['regs']
    back_addr = ((regs[0x56] & 7) << 16 | regs[0x57]) * 2
    back = struct.unpack_from('>H', state['vram'], back_addr & VRAM_MASK)[0]
    order = sorted(((layer_config(regs, n)['priority'], -n, n) for n in layers), reverse=True)
    order = [n for p, _, n in order if p > 0]
    w, h = screen_size(regs)
    out = []
    for y in range(h):
        row = []
        for x in range(w):
            c = back
            for n in order:
                v = layers[n][y][x]
                if v is not None:
                    c = v
                    break
            row.append(c)
        out.append(row)
    return out


def rgb8(word):
    """RGB555 -> 8-bit RGB as v << 3 (what the mednafen core outputs)."""
    r, g, b = word & 31, word >> 5 & 31, word >> 10 & 31
    return r << 3, g << 3, b << 3


def to_image(rows):
    from PIL import Image
    img = Image.new('RGBA', (len(rows[0]), len(rows)))
    img.putdata([(0, 0, 0, 0) if v is None else rgb8(v) + (255,) for row in rows for v in row])
    return img


def layer_refs(cfg, vram):
    """(char numbers referenced by the whole 4-plane scroll screen, [(start, end)] map page bytes)."""
    pw = 2 if cfg['plane'] & 1 else 1
    ph = 2 if cfg['plane'] & 2 else 1
    page_bytes, cells = page_geometry(cfg)
    pages = sorted({((m & ~(pw * ph - 1)) * page_bytes + i * page_bytes) & VRAM_MASK
                    for m in cfg['map'] for i in range(pw * ph)})
    chars = set()
    for base in pages:
        for c in range(cells * cells):
            chars.add(pattern(cfg, vram, base + c * 2 * cfg['pn_words'])[0])
    return chars, [(b, b + page_bytes) for b in pages]


def char_bytes(cfg, cn):
    """VRAM byte range of character cn."""
    units = (1 if cfg['bpp'] == 4 else 2) * (4 if cfg['char2x2'] else 1)
    return cn * 0x20 & VRAM_MASK, (cn * 0x20 & VRAM_MASK) + units * 0x20


def rotation_banks(regs):
    """VRAM banks (start, end) given to RBG0 by RAMCTL when RBG0 is on."""
    if not regs[BGON] >> 4 & 1:
        return []
    return [(i * 0x20000, (i + 1) * 0x20000) for i in range(4) if regs[RAMCTL] >> (2 * i) & 3]


def free_runs(used, lo, hi, min_size=0x100):
    """[(start, end)] runs inside [lo, hi) covered by no used range, at least min_size bytes."""
    mark = bytearray(hi - lo)
    for a, b in used:
        a, b = max(a, lo), min(b, hi)
        if a < b:
            mark[a - lo:b - lo] = b'\1' * (b - a)
    runs, start = [], None
    for i, m in enumerate(mark + b'\1'):
        if not m and start is None:
            start = i
        elif m and start is not None:
            if i - start >= min_size:
                runs.append((lo + start, lo + i))
            start = None
    return runs


def usage(state):
    """Per enabled NBG: characters used, characters the pattern names can reach, free VRAM in that window.
    'Used' VRAM = characters and map pages of every enabled NBG, RBG0 banks, the back screen word.
    Free means unreferenced on this frame only (the game may still write there later)."""
    regs, vram = state['regs'], state['vram']
    cfgs = {n: layer_config(regs, n) for n in enabled_layers(regs)}
    refs = {n: layer_refs(c, vram) for n, c in cfgs.items()}
    used = rotation_banks(regs)
    back = ((regs[0x56] & 7) << 16 | regs[0x57]) * 2 & VRAM_MASK
    used.append((back, back + 2))
    for n, (chars, pages) in refs.items():
        used += pages + [char_bytes(cfgs[n], cn) for cn in chars]
    out = {}
    for n, cfg in cfgs.items():
        if cfg['pn_words'] == 2:
            lo, hi = 0, VRAM_MASK + 1
        else:
            fixed = (cfg['supp_char'] >> 4 if cfg['aux'] else cfg['supp_char'] >> 2) if cfg['char2x2'] else \
                (cfg['supp_char'] >> 2 if cfg['aux'] else cfg['supp_char'])
            span = (0x4000 if cfg['aux'] else 0x1000) if cfg['char2x2'] else (0x1000 if cfg['aux'] else 0x400)
            lo = fixed * span * 0x20 & VRAM_MASK
            hi = lo + span * 0x20
        cell_bytes = char_bytes(cfg, 0)[1]
        runs = free_runs(used, lo, hi)
        out[f'nbg{n}'] = {
            'bpp': cfg['bpp'], 'priority': cfg['priority'],
            'cells_used': len(refs[n][0]),
            'cells_reachable': (hi - lo) // cell_bytes,
            'char_window': [lo, hi],
            'free_bytes': sum(b - a for a, b in runs),
            'free_cells': sum((b - a) // cell_bytes for a, b in runs),
            'free_runs': [[a, b] for a, b in runs],
        }
    return out


def cmd_usage(a):
    print(json.dumps(usage(load_state(a.state)), indent=1))


def cmd_render(a):
    state = load_state(a.state)
    os.makedirs(a.out, exist_ok=True)
    layers, info = {}, {}
    for n in enabled_layers(state['regs']):
        layers[n] = render_layer(state, n)
        to_image(layers[n]).save(os.path.join(a.out, f'nbg{n}.png'))
        info[f'nbg{n}'] = layer_config(state['regs'], n)
    to_image(composite(state, layers)).save(os.path.join(a.out, 'composite.png'))
    with open(os.path.join(a.out, 'layers.json'), 'w') as f:
        json.dump({'screen': screen_size(state['regs']), 'layers': info}, f, indent=1)
    print(f'layers {sorted(layers)} -> {a.out}')


def cmd_roundtrip(a):
    with open(a.input, 'rb') as f:
        data = f.read()
    if encode_cells(decode_cells(data, a.bpp), a.bpp) != data:
        sys.exit(f'vdp2: roundtrip differs for {a.input}')
    print(f'roundtrip ok {len(data)} bytes {len(data) * 8 // (64 * a.bpp)} cells')


def main():
    ap = argparse.ArgumentParser(description='VDP2 cel codec and NBG renderer.')
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('render')
    r.add_argument('--state', required=True)
    r.add_argument('--out', required=True)
    t = sub.add_parser('roundtrip')
    t.add_argument('--input', required=True)
    t.add_argument('--bpp', type=int, choices=(4, 8), required=True)
    u = sub.add_parser('usage')
    u.add_argument('--state', required=True)
    a = ap.parse_args()
    {'render': cmd_render, 'roundtrip': cmd_roundtrip, 'usage': cmd_usage}[a.cmd](a)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as e:
        sys.exit(f'vdp2: {e}')
