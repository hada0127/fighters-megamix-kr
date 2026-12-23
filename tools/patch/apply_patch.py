#!/usr/bin/env python3
"""Apply the Track 01 xdelta3 patch to your own Fighters Megamix (USA) disc.

usage: apply_patch.py --patch FILE.xdelta [--rom DIR] [--out DIR]
  --rom  folder holding "Fighters Megamix (USA)/<the .cue and 42 .bin>" (default $FMM_ROM or rom)
  --out  result folder (default out/applied); gets the patched Track 01 plus copies of the cue
         and the other tracks
Needs xdelta3 and <FILE>.json (shipped with the patch). The source Track 01 sha256 is checked
before applying and the result sha256 after; on any mismatch nothing is left in --out."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

TRACK01 = 'Fighters Megamix (USA)/Fighters Megamix (USA) (Track 01).bin'


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def apply_patch(rom, patch, out):
    if not shutil.which('xdelta3'):
        raise ValueError('xdelta3 not found (install xdelta3)')
    with open(os.path.splitext(patch)[0] + '.json') as f:
        meta = json.load(f)
    src = os.path.join(rom, TRACK01)
    if sha256(src) != meta['source_sha256']:
        raise ValueError('source Track 01 sha256 mismatch: not the supported disc (see docs/INPUT.md)')
    os.makedirs(out, exist_ok=True)
    target = os.path.join(out, os.path.basename(TRACK01))
    tmp = target + '.tmp'
    subprocess.run(['xdelta3', '-d', '-f', '-s', src, patch, tmp], check=True)
    if sha256(tmp) != meta['result_sha256']:
        os.remove(tmp)
        raise ValueError('result sha256 mismatch: patch and source do not belong together')
    os.replace(tmp, target)
    src_dir = os.path.dirname(src)
    for name in sorted(os.listdir(src_dir)):
        if name != os.path.basename(TRACK01):
            shutil.copyfile(os.path.join(src_dir, name), os.path.join(out, name))
    return target


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Apply the Fighters Megamix Korean patch.')
    ap.add_argument('--patch', required=True)
    ap.add_argument('--rom', default=os.environ.get('FMM_ROM', 'rom'))
    ap.add_argument('--out', default=os.path.join('out', 'applied'))
    a = ap.parse_args()
    try:
        print(apply_patch(a.rom, a.patch, a.out), 'sha256 OK')
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as e:
        sys.exit(f'apply_patch: {e}')
