#!/usr/bin/env python3
"""Check the source disc files against docs/INPUT-SHA256SUMS.

usage: verify_source.py [--rom DIR]   (default $FMM_ROM or rom)
Exit 0 and "OK <n> files" when every listed file matches; otherwise exit 1 with one line."""
import argparse
import hashlib
import os
import sys

SUMS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'docs', 'INPUT-SHA256SUMS')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def load_sums(path):
    """[(sha256, relative path)] from a sha256sum-format file."""
    with open(path) as f:
        return [line.rstrip('\n').split('  ', 1) for line in f if line.strip()]


def check(rom, entries):
    """None if every file under rom matches, else a one-line reason."""
    for digest, name in entries:
        path = os.path.join(rom, name)
        if not os.path.isfile(path):
            return f'missing: {name}'
        if sha256(path) != digest:
            return f'sha256 mismatch: {name}'
    return None


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Verify source disc hashes.')
    ap.add_argument('--rom', default=os.environ.get('FMM_ROM', 'rom'))
    a = ap.parse_args()
    entries = load_sums(SUMS)
    err = check(a.rom, entries)
    if err:
        sys.exit(f'verify_source: FAIL {err}')
    print(f'OK {len(entries)} files')
