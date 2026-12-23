#!/usr/bin/env python3
"""Product build: original disc + patches/<component>/writes.toml -> $FMM_OUT/disc/.

usage: build.py [--rom DIR] [--work DIR] [--out DIR] [--components NAME ...]
  --components  component folders under patches/, each with writes.toml or generate.py (default: the names listed in
                patches/release.txt; give the flag with no names for an empty build = original disc)

Every change is an Expected Write {writer, file, offset, expect_sha256, data}. The whole set is
checked against the unmodified source first, then applied once. Overlapping writes, an expectation
mismatch, a write into a protected range of data/codecave.toml or any final difference outside the
registered ranges fail the build. The disc folder is changed only by a finished build (track, cue, links to the audio
tracks and build.json together); a failed one keeps the earlier result. The source folder is never an output.
FMM:<chunk>:<stream offset> writes edit a decompressed gzip member; tools/fmm/archive.py
re-packs it and its file changes are registered as derived writes of writer "fmm". Such a write may
add `move = true` to relocate the stream even when it fits its slot (exercises the pointer path)."""
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tomllib

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'disc'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'fmm'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'patch'))
import archive  # noqa: E402
import verify_source  # noqa: E402
from apply_patch import check_separate, staged  # noqa: E402
from discfs import SEC, TRACK01, USR, listing, read_user  # noqa: E402
from rebuild import rebuild  # noqa: E402

POINTERS = os.path.join(ROOT, 'data', 'fmm_pointers.csv')
LIMITS = os.path.join(ROOT, 'data', 'fmm_limits.toml')
CAVES = os.path.join(ROOT, 'data', 'codecave.toml')


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def generated_writes(path, files):
    """Expected Writes a component makes at build time: generate(files) of its generate.py."""
    spec = importlib.util.spec_from_file_location('component_' + os.path.basename(os.path.dirname(path)), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.generate(files)


def load_writes(patches_dir, components, files):
    """Expected Writes of the named components: generated, or from writes.toml with data decoded from hex."""
    writes = []
    for name in components:
        generator = os.path.join(patches_dir, name, 'generate.py')
        if os.path.isfile(generator):
            writes += generated_writes(generator, files)
            continue
        with open(os.path.join(patches_dir, name, 'writes.toml'), 'rb') as f:
            for w in tomllib.load(f).get('write', []):
                writes.append(dict(w, data=bytes.fromhex(w['data'])))
    return writes


def check_expected(writes, files):
    """Fail unless every write lies inside its source and matches expect_sha256."""
    for w in writes:
        src = files.get(w['file'])
        end = w['offset'] + len(w['data'])
        if src is None or w['offset'] < 0 or end > len(src):
            raise ValueError(f"{w['writer']}: {w['file']}+{w['offset']:#x} outside source")
        if sha256(src[w['offset']:end]) != w['expect_sha256']:
            raise ValueError(f"{w['writer']}: expectation mismatch at {w['file']}+{w['offset']:#x}")


def check_overlaps(ranges):
    """ranges: [(writer, file, start, end)]. Fail on any two that overlap in one file."""
    last = {}
    for writer, file, start, end in sorted(ranges, key=lambda r: (r[1], r[2])):
        prev = last.get(file)
        if prev and start < prev[2]:
            raise ValueError(f'overlap in {file}: {prev[0]} {prev[1]:#x}-{prev[2]:#x} and '
                             f'{writer} {start:#x}-{end:#x}')
        if not prev or end > prev[2]:
            last[file] = (writer, start, end)


def check_protected(ranges, protected):
    """Fail when a range [(writer, file, start, end)] touches one of [{file, offset, size}] (data/codecave.toml)."""
    for writer, file, start, end in ranges:
        for p in protected:
            if file == p['file'] and start < p['offset'] + p['size'] and end > p['offset']:
                raise ValueError(f"{writer}: write at {file}+{start:#x}-{end:#x} into the protected range "
                                 f"{p['offset']:#x}-{p['offset'] + p['size']:#x}")


def diff_spans(old, new):
    """[(start, end)] of byte runs where two equal-length buffers differ."""
    spans, start = [], None
    for i in range(len(old)):
        if old[i] != new[i]:
            if start is None:
                start = i
        elif start is not None:
            spans.append((start, i))
            start = None
    if start is not None:
        spans.append((start, len(old)))
    return spans


def unregistered(old, new, ranges):
    """First differing offset not covered by [(start, end)], or None."""
    for start, end in diff_spans(old, new):
        for i in range(start, end):
            if not any(s <= i < e for s, e in ranges):
                return i
    return None


def apply_fmm(writes, files):
    """Apply FMM:<chunk>:<offset> writes; return (new files, derived ranges)."""
    if not writes:
        return {}, []
    for path in (POINTERS, LIMITS):
        if not os.path.isfile(path):
            raise ValueError(f'FMM change requested but {os.path.relpath(path, ROOT)} is missing')
    rows = archive.pointer_rows(POINTERS)
    exe, arc = files['1ST_READ.DAT'], files['FMM_DATA.DAT']
    spans = archive.chunks(exe, arc)
    streams = {}  # FMM:<chunk>:<offset> name -> decompressed member
    for w in writes:
        if w['file'] in streams:
            continue
        _, chunk, offset = w['file'].split(':')
        lo, hi = spans[int(chunk)]
        found = {p: raw for p, _, raw in archive.streams(arc[lo:hi])}
        if int(offset, 0) not in found:
            raise ValueError(f"{w['writer']}: no gzip member at {w['file']}")
        streams[w['file']] = found[int(offset, 0)]
    check_expected(writes, streams)
    check_overlaps([(w['writer'], w['file'], w['offset'], w['offset'] + len(w['data'])) for w in writes])
    new_exe, new_arc = exe, arc
    for name, raw in streams.items():
        raw = bytearray(raw)
        for w in writes:
            if w['file'] == name:
                raw[w['offset']:w['offset'] + len(w['data'])] = w['data']
        _, chunk, offset = name.split(':')
        move = any(w.get('move') for w in writes if w['file'] == name)
        new_exe, new_arc, _ = archive.replace(new_exe, new_arc, int(chunk), int(offset, 0), bytes(raw),
                                              rows, LIMITS, move)
    new = {'1ST_READ.DAT': new_exe, 'FMM_DATA.DAT': new_arc}
    derived = [('fmm', name, s, e) for name in new for s, e in diff_spans(files[name], new[name])]
    return new, derived


def plan_and_apply(writes, files):
    """Check every Expected Write against the source files and apply them once.
    Returns (new files {name: bytes} for changed files, ranges [(writer, file, start, end)])."""
    fmm = [w for w in writes if w['file'].startswith('FMM:')]
    direct = [w for w in writes if not w['file'].startswith('FMM:')]
    check_expected(direct, files)
    new, derived = apply_fmm(fmm, files)
    ranges = derived + [(w['writer'], w['file'], w['offset'], w['offset'] + len(w['data'])) for w in direct]
    check_overlaps(ranges)
    with open(CAVES, 'rb') as f:
        check_protected(ranges, tomllib.load(f)['protected'])
    for w in direct:
        buf = bytearray(new.get(w['file'], files[w['file']]))
        buf[w['offset']:w['offset'] + len(w['data'])] = w['data']
        new[w['file']] = bytes(buf)
    for name, data in new.items():
        bad = unregistered(files[name], data, [(s, e) for _, f, s, e in ranges if f == name])
        if bad is not None:
            raise ValueError(f'unregistered change in {name} at {bad:#x}')
    return new, ranges


def track_ranges(entries, ranges):
    """Map file ranges to Track 01 byte ranges of user data (files are contiguous sectors)."""
    lba = {name: l for name, l, _, isdir, _ in entries if not isdir}
    out = []
    for _, file, start, end in ranges:
        for pos in range(start, end):
            sector, off = divmod(pos, USR)
            t = (lba[file] + sector) * SEC + 16 + off
            if out and out[-1][1] == t:
                out[-1][1] = t + 1
            else:
                out.append([t, t + 1])
    return sorted(out)


def build(rom, work, out, components, patches_dir=os.path.join(ROOT, 'patches')):
    """Build Track 01 and the disc folder; return the manifest dict."""
    sums = verify_source.load_sums(verify_source.SUMS)
    err = verify_source.check(rom, sums)
    if err:
        raise ValueError('source ' + err)
    track = os.path.join(rom, TRACK01)
    src_dir, disc, files_dir = os.path.dirname(track), os.path.join(out, 'disc'), os.path.join(work, 'build', 'files')
    check_separate(src_dir, disc)
    check_separate(src_dir, files_dir)
    with open(track, 'rb') as f:
        entries = listing(f)
        files = {name: read_user(f, l, (size + USR - 1) // USR)[:size]
                 for name, l, size, isdir, _ in entries if not isdir}
    writes = load_writes(patches_dir, components, files)
    new, ranges = plan_and_apply(writes, files)
    os.makedirs(files_dir, exist_ok=True)
    for name, data in files.items():
        path = os.path.join(files_dir, name)
        if os.path.lexists(path):
            os.remove(path)  # may be a link: never write through it
        with open(path, 'xb') as f:
            f.write(new.get(name, data))
    with staged(disc) as stage:
        target = os.path.join(stage, os.path.basename(TRACK01))
        rebuild(track, files_dir, target)
        with open(track, 'rb') as a, open(target, 'rb') as b:
            src, img = a.read(), b.read()
        tr = track_ranges(entries, ranges)
        allowed = {s // SEC for s, _ in tr}  # each track range lies inside one sector
        changed = {i for i in range(len(src) // SEC) if src[i * SEC:(i + 1) * SEC] != img[i * SEC:(i + 1) * SEC]}
        if changed - allowed:
            raise ValueError(f'unregistered sector change {sorted(changed - allowed)[:5]}')
        for name in sorted(os.path.basename(n) for _, n in sums if n != TRACK01):
            if name.endswith('.cue'):
                shutil.copyfile(os.path.join(src_dir, name), os.path.join(stage, name))
            else:
                os.symlink(os.path.abspath(os.path.join(src_dir, name)), os.path.join(stage, name))
        manifest = {
            'track': os.path.basename(TRACK01),
            'source_sha256': sha256(src),
            'result_sha256': sha256(img),
            'components': list(components),
            'writes': [{'writer': w, 'file': f, 'offset': s, 'size': e - s}
                       for w, f, s, e in sorted(ranges, key=lambda r: (r[1], r[2]))],
            'track_ranges': tr,
        }
        with open(os.path.join(stage, 'build.json'), 'w') as f:
            json.dump(manifest, f, indent=1)
    return manifest


def main():
    ap = argparse.ArgumentParser(description='Build the product disc from Expected Writes.')
    ap.add_argument('--rom', default=os.environ.get('FMM_ROM', 'rom'))
    ap.add_argument('--work', default=os.environ.get('FMM_WORK', 'work'))
    ap.add_argument('--out', default=os.environ.get('FMM_OUT', 'out'))
    ap.add_argument('--components', nargs='*')
    a = ap.parse_args()
    patches = os.path.join(ROOT, 'patches')
    comps = a.components if a.components is not None else open(
        os.path.join(patches, 'release.txt')).read().split()
    m = build(a.rom, a.work, a.out, comps)
    print(f"components {m['components']} writes {len(m['writes'])} sha256 {m['result_sha256']}")


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, tomllib.TOMLDecodeError) as e:
        sys.exit(f'build: {e}')
