#!/usr/bin/env python3
"""Write files back into a copy of the original MODE1/2352 data track, regenerating EDC/ECC.
No new ISO is built: only sectors whose user data changed are rewritten.

usage: rebuild.py [--rom DIR] [--work DIR] [--out DIR]
         reads <work>/files/, writes <out>/disc/<Track 01 name>
       rebuild.py --verify TRACK
         recompute EDC/ECC of every sector and report mismatches (exit 1 if any)
A file may change size only within its allocated sectors."""
import argparse
import os
import struct
import sys

from discfs import SEC, TRACK01, USR, listing, read_user

_F = [0] * 256
_B = [0] * 256
_E = [0] * 256
for _i in range(256):
    _j = ((_i << 1) ^ (0x11D if _i & 0x80 else 0)) & 0xFF
    _F[_i] = _j
    _B[_i ^ _j] = _i
    _e = _i
    for _ in range(8):
        _e = (_e >> 1) ^ (0xD8018001 if _e & 1 else 0)
    _E[_i] = _e


def _ecc(s, major, minor, mmult, minc, dest):
    size = major * minor
    for m in range(major):
        idx, a, b = (m >> 1) * mmult + (m & 1), 0, 0
        for _ in range(minor):
            t = s[12 + idx]
            idx += minc
            if idx >= size:
                idx -= size
            a = _F[a ^ t]
            b ^= t
        a = _B[_F[a] ^ b]
        s[dest + m] = a
        s[dest + major + m] = a ^ b


def encode(sector):
    """Return the MODE1 sector with EDC, zero field and P/Q ECC recomputed."""
    s = bytearray(sector)
    edc = 0
    for v in s[:2064]:
        edc = (edc >> 8) ^ _E[(edc ^ v) & 0xFF]
    s[2064:2068] = struct.pack('<I', edc)
    s[2068:2076] = bytes(8)
    _ecc(s, 86, 24, 2, 86, 2076)
    _ecc(s, 52, 43, 86, 88, 2248)
    return bytes(s)


def _write_user(img, lba, data):
    o = lba * SEC
    old = bytes(img[o:o + SEC])
    if old[16:16 + USR] != data:
        img[o:o + SEC] = encode(old[:16] + data + old[16 + USR:])


def rebuild(orig, files_dir, out):
    """Copy orig to out with changed files written in place; return changed file names."""
    with open(orig, 'rb') as f:
        img = bytearray(f.read())
        ents = [e for e in listing(f) if not e[3]]
        starts = sorted(e[1] for e in ents) + [len(img) // SEC]
        changed = []
        for name, lba, size, _, (dlba, doff) in ents:
            with open(os.path.join(files_dir, name), 'rb') as n:
                new = n.read()
            if new == read_user(f, lba, (size + USR - 1) // USR)[:size]:
                continue
            room = starts[starts.index(lba) + 1] - lba
            if len(new) > room * USR:
                raise ValueError(f'{name}: {len(new)} bytes > {room * USR} allocated')
            n = (max(len(new), size) + USR - 1) // USR
            pad = new + bytes(n * USR - len(new))
            for i in range(n):
                _write_user(img, lba + i, pad[i * USR:(i + 1) * USR])
            if len(new) != size:
                o = dlba * SEC + 16
                d = bytearray(img[o:o + USR])
                struct.pack_into('<I', d, doff + 10, len(new))
                struct.pack_into('>I', d, doff + 14, len(new))
                _write_user(img, dlba, bytes(d))
            changed.append(name)
    if os.path.exists(out) and os.path.samefile(orig, out):
        raise ValueError(f'{out} is the source track')
    os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
    with open(out, 'wb') as o:
        o.write(img)
    return changed


def verify(img):
    """Indices of sectors whose stored EDC/ECC differ from a recomputation."""
    return [i for i in range(len(img) // SEC)
            if encode(img[i * SEC:(i + 1) * SEC]) != img[i * SEC:(i + 1) * SEC]]


def main():
    ap = argparse.ArgumentParser(description='Rebuild Track 01 or verify its EDC/ECC.')
    ap.add_argument('--rom', default=os.environ.get('FMM_ROM', 'rom'))
    ap.add_argument('--work', default=os.environ.get('FMM_WORK', 'work'))
    ap.add_argument('--out', default=os.environ.get('FMM_OUT', 'out'))
    ap.add_argument('--verify', metavar='TRACK')
    a = ap.parse_args()
    if a.verify:
        with open(a.verify, 'rb') as f:
            img = f.read()
        bad = verify(img)
        print(f'sectors {len(img) // SEC} edc/ecc mismatch {len(bad)} {bad[:10]}')
        return 1 if bad else 0
    out = os.path.join(a.out, 'disc', os.path.basename(TRACK01))
    changed = rebuild(os.path.join(a.rom, TRACK01), os.path.join(a.work, 'files'), out)
    print(f'{out} changed {changed}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError) as e:
        sys.exit(f'rebuild: {e}')
