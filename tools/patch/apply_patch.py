#!/usr/bin/env python3
"""Apply the Track 01 xdelta3 patch to your own Fighters Megamix (USA) disc.

usage: apply_patch.py --patch FILE.xdelta [--rom DIR] [--out DIR]
  --rom  folder holding "Fighters Megamix (USA)/<the .cue and 42 .bin>" (default $FMM_ROM or rom)
  --out  result folder (default out/applied), not the source folder; gets the patched Track 01 plus copies of
         the cue and the 41 audio tracks
Needs xdelta3 and <FILE>.json (shipped with the patch), nothing else of the repository. The sha256 of all 43 source
files is checked before applying and that of the result after. The files are put together in a temporary folder
inside --out and moved into place at the end: a failed run adds nothing and keeps an earlier result."""
import argparse
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

TRACK01 = 'Fighters Megamix (USA)/Fighters Megamix (USA) (Track 01).bin'
COMPANIONS = {'Fighters Megamix (USA).cue', *(f'Fighters Megamix (USA) (Track {i:02}).bin' for i in range(2, 43))}


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def check_separate(src_dir, out):
    """Fail if `out` is the source folder or lies inside it, also through links."""
    path = os.path.realpath(out)
    while True:
        if os.path.exists(path) and os.path.samefile(path, src_dir):
            raise ValueError(f'output folder {out} is inside the source disc folder {src_dir}')
        if path == os.path.dirname(path):
            return
        path = os.path.dirname(path)


def install(new, old, out):
    """Move every file of `new` into `out`, keeping what it replaces in `old`; undo everything on an error."""
    names = sorted(os.listdir(new))
    for name in names:
        path = os.path.join(out, name)
        if os.path.isdir(path) and not os.path.islink(path):
            raise ValueError(f'{path} is a folder, not replaced')
    try:
        for name in names:
            if os.path.lexists(os.path.join(out, name)):
                os.replace(os.path.join(out, name), os.path.join(old, name))
            os.replace(os.path.join(new, name), os.path.join(out, name))
    except BaseException:
        for name in names:
            if os.path.lexists(os.path.join(old, name)):
                os.replace(os.path.join(old, name), os.path.join(out, name))
            elif not os.path.lexists(os.path.join(new, name)):
                os.remove(os.path.join(out, name))
        raise


@contextlib.contextmanager
def staged(out):
    """Temporary folder whose files move into `out` together when the block succeeds; a failure leaves `out` as it was.
    A link in `out` is replaced, never written through. If even the undo fails, the replaced files are kept."""
    created = not os.path.isdir(out)
    os.makedirs(out, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix='.tmp-', dir=out)
    new, old = os.path.join(tmp, 'new'), os.path.join(tmp, 'old')
    try:
        os.mkdir(new)
        os.mkdir(old)
        yield new
        install(new, old, out)
    except BaseException as e:
        if os.path.isdir(old) and os.listdir(old):
            raise OSError(f'{e}; could not put the earlier files back, they are kept in {old}') from e
        shutil.rmtree(tmp)
        if created:
            os.rmdir(out)
        raise
    shutil.rmtree(tmp)


def check_source(src_dir, sums):
    """Fail unless every file {name: sha256} is in the source folder."""
    for name, digest in sums.items():
        path = os.path.join(src_dir, name)
        if not os.path.isfile(path):
            raise ValueError(f'source file missing: {name} (see docs/INPUT.md for the supported disc)')
        if sha256(path) != digest:
            raise ValueError(f'source sha256 mismatch: {name}: not the supported disc (see docs/INPUT.md)')


def apply_patch(rom, patch, out):
    if not shutil.which('xdelta3'):
        raise ValueError('xdelta3 not found (install xdelta3)')
    with open(os.path.splitext(patch)[0] + '.json') as f:
        meta = json.load(f)
    if set(meta['companions']) != COMPANIONS:
        raise ValueError('the .json does not list the cue and tracks 02-42 of the disc')
    src = os.path.join(rom, TRACK01)
    src_dir, track = os.path.split(src)
    check_source(src_dir, {track: meta['source_sha256'], **meta['companions']})
    check_separate(src_dir, out)
    with staged(out) as new:
        target = os.path.join(new, track)
        subprocess.run(['xdelta3', '-d', '-f', '-s', src, patch, target], check=True)
        if sha256(target) != meta['result_sha256']:
            raise ValueError('result sha256 mismatch: patch and source do not belong together')
        for name in meta['companions']:
            shutil.copyfile(os.path.join(src_dir, name), os.path.join(new, name))
    return os.path.join(out, track)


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
