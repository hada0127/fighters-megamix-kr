#!/usr/bin/env python3
"""Read the parts of a Beetle Saturn (mednafen_saturn libretro) savestate that task P1 measures.

usage: mstate.py STATE        prints the VDP1/VDP2 registers as JSON

Savestate layout: 32-byte header, then sections {char name[32], u32le size, vars}; each var is
{u8 name_len, name, u32le size, data}. Saturn RAM/VRAM/framebuffers are stored as little-endian u16."""
import json
import struct
import sys

V1_REGS = ('VDP1_TVMR', 'VDP1_FBCR', 'PTMR', 'EDSR', 'FBDrawWhich', 'VDP1_SysClipX', 'VDP1_SysClipY',
           'VDP1_UserClipX1', 'VDP1_UserClipY1', 'VDP1_LocalX', 'VDP1_LocalY')
FB_W, FB_H = 512, 256


def var_offsets(buf):
    """{(section, var): (offset, size)} of a savestate buffer."""
    p, out = 32, {}
    while p + 36 <= len(buf):
        name = buf[p:p + 32].split(b'\0')[0].decode('latin1')
        size = struct.unpack_from('<I', buf, p + 32)[0]
        p += 36
        end = p + size
        while p < end:
            n = buf[p]
            key = buf[p + 1:p + 1 + n].decode('latin1')
            sz = struct.unpack_from('<I', buf, p + 1 + n)[0]
            p += 5 + n
            out[(name, key)] = (p, sz)
            p += sz
    return out


def sections(buf):
    """{section: {var: bytes}} of a savestate buffer."""
    out = {}
    for (sec, var), (p, sz) in var_offsets(buf).items():
        out.setdefault(sec, {})[var] = buf[p:p + sz]
    return out


class State:
    def __init__(self, path):
        with open(path, 'rb') as f:
            s = sections(f.read())
        self.v1, self.v2 = s['VDP1'], s['VDP2']

    def regs(self):
        r = {k: int.from_bytes(self.v1[k], 'little', signed=True) for k in V1_REGS}
        r['TVMD'] = struct.unpack_from('<H', self.v2['RawRegs'], 0)[0]
        r['Odd'] = self.v2['Odd'][0]
        return r

    def next_fb(self):
        """Framebuffer VDP1 drew during this frame; VDP2 shows it in the next field. (The other one is
        the buffer just displayed, which VDP1 erases line by line behind the display.) In double
        interlace its rows hold the lines of parity FBCR.DIL of this same state.
        Returns FB_H rows of FB_W u16 (RGB555, bit 15 = MSB). Fails while drawing is still running."""
        if self.v1['DrawingActive'][0]:
            raise ValueError('VDP1 still drawing at this savestate')
        which = self.v1['FBDrawWhich'][0]
        raw = self.v1['&FB[0][0]'][which * FB_W * FB_H * 2:(which + 1) * FB_W * FB_H * 2]
        px = struct.unpack(f'<{FB_W * FB_H}H', raw)
        return [px[y * FB_W:(y + 1) * FB_W] for y in range(FB_H)]

    def command_xs(self):
        """X coordinates (XA..XD) of every VDP1 drawing command up to the end bit: a game-state fingerprint
        that the Y projection does not touch."""
        vram, out = self.v1['VRAM'], []
        for c in range(0, len(vram) // 32):
            ctrl = struct.unpack_from('<H', vram, c * 32)[0]
            if ctrl & 0x8000:
                break
            if ctrl & 0xF >= 8:  # clip / local-coordinate commands carry no game geometry
                continue
            out.append(tuple(struct.unpack_from('<h', vram, c * 32 + 12 + i * 4)[0] for i in range(4)))
        return out


if __name__ == '__main__':
    print(json.dumps(State(sys.argv[1]).regs()))
