#!/usr/bin/env python3
"""Read the ISO9660 filesystem of a MODE1/2352 data track and extract its files.

usage: discfs.py [--rom DIR] [--work DIR]
  --rom   source disc folder (default $FMM_ROM or rom)
  --work  output root; files go to <work>/files/ (default $FMM_WORK or work)
Prints one "name lba size" line per file. Read-only on the input."""
import argparse
import os
import struct
import sys

SEC, OFF, USR = 2352, 16, 2048
TRACK01 = 'Fighters Megamix (USA)/Fighters Megamix (USA) (Track 01).bin'


def read_user(f, lba, n=1):
    """User data (2048 bytes per sector) of n sectors starting at lba."""
    out = bytearray()
    for i in range(n):
        f.seek((lba + i) * SEC + OFF)
        out += f.read(USR)
    return bytes(out)


def _walk(f, lba, size, prefix):
    data = read_user(f, lba, (size + USR - 1) // USR)
    p = 0
    while p < size:
        ln = data[p]
        if ln == 0:  # records never cross a sector; skip to the next one
            p = (p // USR + 1) * USR
            continue
        r = data[p:p + ln]
        elba, esize = struct.unpack_from('<I', r, 2)[0], struct.unpack_from('<I', r, 10)[0]
        flags, nl = r[25], r[32]
        name = r[33:33 + nl]
        rec = (lba + p // USR, p % USR)
        p += ln
        if name in (b'\0', b'\1'):
            continue
        nm = prefix + name.decode('ascii')
        if flags & 2:
            yield nm + '/', elba, esize, True, rec
            yield from _walk(f, elba, esize, nm + '/')
        else:
            yield nm.split(';')[0], elba, esize, False, rec


def listing(f):
    """[(name, lba, size, is_dir, (dir_record_lba, offset_in_sector))] of the whole tree."""
    pvd = read_user(f, 16)
    if pvd[1:6] != b'CD001':
        raise ValueError('no ISO9660 primary volume descriptor at LBA 16')
    root = pvd[156:190]
    return list(_walk(f, struct.unpack_from('<I', root, 2)[0], struct.unpack_from('<I', root, 10)[0], ''))


def extract(track, out_dir):
    """Write every file of the track under out_dir; return the file entries."""
    files = []
    with open(track, 'rb') as f:
        for name, lba, size, isdir, rec in listing(f):
            path = os.path.join(out_dir, name)
            if isdir:
                os.makedirs(path, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as o:
                o.write(read_user(f, lba, (size + USR - 1) // USR)[:size])
            files.append((name, lba, size))
    return files


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Extract Track 01 files.')
    ap.add_argument('--rom', default=os.environ.get('FMM_ROM', 'rom'))
    ap.add_argument('--work', default=os.environ.get('FMM_WORK', 'work'))
    a = ap.parse_args()
    try:
        for name, lba, size in extract(os.path.join(a.rom, TRACK01), os.path.join(a.work, 'files')):
            print(name, lba, size)
    except (OSError, ValueError) as e:
        sys.exit(f'discfs: {e}')
