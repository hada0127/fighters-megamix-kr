#!/usr/bin/env python3
"""Make the Track 01 xdelta3 (VCDIFF) patch from a product build and check its payload.

usage: make_patch.py [--rom DIR] [--out DIR] [--name NAME]
  reads  <out>/disc/<Track 01> and <out>/disc/build.json (written by build.py)
  writes <out>/patch/<name>.xdelta and <name>.json {track, source_sha256, result_sha256}

Payload check (plan D7): every literal (ADD/RUN) the patch carries must lie inside a registered
write range of build.json or inside the EDC/ECC field of a sector holding one. Any other literal
fails the run and no patch is left behind. The literal table is printed."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

SEC, EDC = 2352, 2064  # EDC, zero field and P/Q ECC: bytes 2064..2351 of a MODE1 sector
TRACK01 = 'Fighters Megamix (USA)/Fighters Megamix (USA) (Track 01).bin'
INST = re.compile(r'\b(ADD|RUN|CPY_\d+)\s+(\d+)')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def literals(printdelta):
    """[(target offset, size, 'ADD'|'RUN')] from `xdelta3 printdelta` output."""
    out, pos = [], 0
    for line in printdelta.splitlines():
        m = re.match(r'\s+(\d{6,})\s', line)
        if not m:
            continue
        if int(m.group(1)) != pos:  # the offset column is the absolute target offset
            raise ValueError(f'printdelta offset mismatch: {line.strip()}')
        for kind, size in INST.findall(line):
            if not kind.startswith('CPY'):
                out.append((pos, int(size), kind))
            pos += int(size)
    return out


def allowed_ranges(track_ranges):
    """Registered user-data ranges plus the EDC/ECC field of each of their sectors, merged."""
    rs = [tuple(r) for r in track_ranges] + [(s // SEC * SEC + EDC, s // SEC * SEC + SEC) for s, _ in track_ranges]
    merged = []
    for s, e in sorted(rs):
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return merged


def outside(lits, allowed):
    """Literals not fully inside one allowed range."""
    return [l for l in lits if not any(s <= l[0] and l[0] + l[1] <= e for s, e in allowed)]


def check_payload(patch, track_ranges):
    """Print the literal table; fail if any literal lies outside the allowed ranges."""
    pd = subprocess.run(['xdelta3', 'printdelta', patch], check=True, capture_output=True, text=True).stdout
    lits = literals(pd)
    for pos, size, kind in lits:
        print(f'literal {kind} track+{pos:#x} sector {pos // SEC} +{pos % SEC} size {size}')
    print(f'literals {len(lits)} bytes {sum(l[1] for l in lits)} patch {os.path.getsize(patch)}')
    bad = outside(lits, allowed_ranges(track_ranges))
    if bad:
        raise ValueError(f'literal outside registered ranges at track+{bad[0][0]:#x} size {bad[0][1]}')


def make_patch(rom, out, name):
    if not shutil.which('xdelta3'):
        raise ValueError('xdelta3 not found (install extra/xdelta3)')
    src = os.path.join(rom, TRACK01)
    tgt = os.path.join(out, 'disc', os.path.basename(TRACK01))
    with open(os.path.join(out, 'disc', 'build.json')) as f:
        manifest = json.load(f)
    meta = {'track': os.path.basename(TRACK01), 'source_sha256': sha256(src), 'result_sha256': sha256(tgt)}
    if (meta['source_sha256'], meta['result_sha256']) != (manifest['source_sha256'], manifest['result_sha256']):
        raise ValueError('source or product sha256 differs from build.json')
    os.makedirs(os.path.join(out, 'patch'), exist_ok=True)
    patch = os.path.join(out, 'patch', name + '.xdelta')
    subprocess.run(['xdelta3', '-e', '-9', '-S', 'none', '-A', '-f', '-B', str(os.path.getsize(src)),
                    '-s', src, tgt, patch], check=True)
    try:
        check_payload(patch, manifest['track_ranges'])
    except BaseException:
        os.remove(patch)
        raise
    with open(os.path.join(out, 'patch', name + '.json'), 'w') as f:
        json.dump(meta, f, indent=1)
    return patch


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Make and check the Track 01 xdelta3 patch.')
    ap.add_argument('--rom', default=os.environ.get('FMM_ROM', 'rom'))
    ap.add_argument('--out', default=os.environ.get('FMM_OUT', 'out'))
    ap.add_argument('--name', default='fighters-megamix-kr')
    a = ap.parse_args()
    try:
        print(make_patch(a.rom, a.out, a.name))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as e:
        sys.exit(f'make_patch: {e}')
