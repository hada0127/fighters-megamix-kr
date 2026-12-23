#!/usr/bin/env python3
"""Make the Track 01 xdelta3 (VCDIFF) patch from a product build and check its payload.

usage: make_patch.py [--rom DIR] [--out DIR] [--name NAME]
  reads  <out>/disc/<Track 01> and <out>/disc/build.json (written by build.py)
  writes <out>/patch/<name>.xdelta and <name>.json {track, source_sha256, result_sha256}

The patch is written by vcdiff.py: unchanged bytes and everything the source holds elsewhere are copies.
Payload check (plan D7), on the finished file as xdelta3 reads it: every literal (ADD/RUN) must lie inside a
registered write range of build.json or inside the EDC/ECC field of a sector holding one, and no literal may hold
8 bytes in a row that occur anywhere in the source track. Otherwise the run fails and no patch is left behind."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcdiff  # noqa: E402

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


def check_payload(patch, source, target, track_ranges):
    """Fail if a literal lies outside the allowed ranges or carries bytes of the source; print the totals."""
    pd = subprocess.run(['xdelta3', 'printdelta', patch], check=True, capture_output=True, text=True).stdout
    lits = literals(pd)
    bad = outside(lits, allowed_ranges(track_ranges))
    if bad:
        raise ValueError(f'literal outside registered ranges at track+{bad[0][0]:#x} size {bad[0][1]}')
    found = vcdiff.source_index(source, target, [(pos, pos + size) for pos, size, _ in lits])
    if found:
        raise ValueError(f'{len(found)} literal strings occur in the source, first at track+{min(found.values()):#x}')
    edc = sum(size for pos, size, _ in lits if pos % SEC >= EDC)
    print(f'literals {len(lits)} bytes {sum(l[1] for l in lits)} (EDC/ECC {edc}) patch {os.path.getsize(patch)}; '
          f'outside registered ranges 0, {vcdiff.GRAM}-byte strings of the source 0')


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
    with open(src, 'rb') as f, open(tgt, 'rb') as g:
        source, target = f.read(), g.read()
    with open(patch, 'wb') as f:
        f.write(vcdiff.encode(source, target, SEC, allowed_ranges(manifest['track_ranges'])))
    try:
        check_payload(patch, source, target, manifest['track_ranges'])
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
