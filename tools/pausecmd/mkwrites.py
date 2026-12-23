#!/usr/bin/env python3
"""Expected Writes of the pausecmd component: resident code, three hooks, the body and the 32 list blocks (docs/qa/D1.md).

usage: mkwrites.py [--files DIR]     write patches/pausecmd/writes.toml (git-ignored: it holds rendered text and
                                     icon data) for a build.py that does not call patches/pausecmd/generate.py
Blocks go to the unused end of the game's own move chunks: every chunk holds 120 map slots for names (0x120 bytes) and
for conditions (0x180 bytes) but only as many moves as the character has, and nothing reads the slots behind them."""
import argparse
import hashlib
import os
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'tools/pausecmd'), str(ROOT / 'tools/asm')]
import lists  # noqa: E402
import movelist  # noqa: E402
import sh2asm  # noqa: E402
import sh2enc  # noqa: E402

EXE, ARCHIVE = '1ST_READ.DAT', 'FMM_DATA.DAT'
CAVE, CAVE_SIZE = 0x060063D0, 0x140                 # resident code: data/codecave.toml, owner pausecmd
BODY = 0x00234000                                   # LWRAM of the body, one sector on the disc
SLOT_BYTES = 0x8000                                 # LWRAM per fighter (0x00224000 / 0x0022C000)
MAP_SLOTS, SECTOR = 120, movelist.SECTOR
HOOKS = ((0x060433E8, 0x0602E338, 'load_hook'), (0x06042E24, 0x06042E28, 'pause_hook'),
         (0x06042E10, 0x06020144, 'start_gate'))    # (literal address, original target, cave routine)


def code(table, body_block):
    """(resident bytes, body bytes, labels) with the list block table and the {sectors, first} of the body filled in."""
    listing, labels = sh2enc.assemble((ROOT / 'tools/pausecmd/pausecmd.src').read_text().splitlines())
    [(cave, resident), (start, body)] = sh2asm.assemble('\n'.join(listing))
    at, slot = labels['blocks'] - start, labels['L_bodyblock'] - cave
    if (cave, start) != (CAVE, BODY) or at + len(table) != len(body):
        raise ValueError(f'segments at {cave:#x} and {start:#x}, block table at {at:#x}')
    if len(resident) > CAVE_SIZE or len(body) > SECTOR:
        raise ValueError(f'resident code {len(resident)} of {CAVE_SIZE} bytes, body {len(body)} of {SECTOR}')
    return resident[:slot] + body_block + resident[slot + 4:], body[:at] + table, labels


def free_sectors(exe, archive):
    """[[first sector, sectors]] of whole sectors behind the used map slots, checked to hold only filler."""
    out = []
    for c in range(32):
        m = movelist.character(exe, archive, c)
        if m['chunk'] is None:
            continue
        chunk_start = struct.unpack_from('>H', exe, movelist.TABLE + 4 * m['chunk'] + 2 - movelist.BASE)[0]
        for part, size in (('conds', 0x180), ('names', 0x120)):
            lo, hi = (m[part]['maps'] + n * size for n in (m['n'], MAP_SLOTS))
            if len(set(struct.unpack(f'>{(hi - lo) // 2}H', m['data'][lo:hi]))) != 1:
                raise ValueError(f"chunk {m['chunk']}: {part} slots behind move {m['n']} are not empty")
            first, last = -(-lo // SECTOR), hi // SECTOR
            out.append([chunk_start + first, last - first])
    return out


def place(blocks, free):
    """[(first sector, sectors)] per block: largest block first, each into the smallest free run that takes it."""
    free, out = [list(f) for f in free], [None] * len(blocks)
    for i in sorted(range(len(blocks)), key=lambda i: -len(blocks[i])):
        need = -(-len(blocks[i]) // SECTOR)
        run = min((f for f in free if f[1] >= need), key=lambda f: f[1], default=None)
        if run is None:
            raise ValueError(f'no free run of {need} sectors for the list of character {i}')
        out[i] = (run[0], need)
        run[0] += need
        run[1] -= need
    return out


def writes(files):
    """[{writer, file, offset, expect_sha256, data}] from {disc file name: original bytes}."""
    exe, archive = files[EXE], files[ARCHIVE]
    blocks = lists.blocks(exe, archive)
    if max(map(len, blocks)) > SLOT_BYTES:
        raise ValueError('list block larger than its slot')
    *spots, body_spot = place([*blocks, bytes(SECTOR)], free_sectors(exe, archive))
    entries = [struct.pack('>HH', n, first) for first, n in (*spots, body_spot)]
    resident, body, labels = code(b''.join(entries[:-1]), entries[-1])
    out = [(EXE, CAVE - movelist.BASE, resident), (ARCHIVE, body_spot[0] * SECTOR, body)]
    for literal, target, routine in HOOKS:
        if movelist.u32(exe, literal) != target:
            raise ValueError(f'hook literal {literal:#x} does not hold {target:#x}')
        out.append((EXE, literal - movelist.BASE, struct.pack('>I', labels[routine])))
    out += [(ARCHIVE, first * SECTOR, data) for (first, _), data in zip(spots, blocks)]
    return [{'writer': 'pausecmd', 'file': file, 'offset': offset, 'data': data,
             'expect_sha256': hashlib.sha256(files[file][offset:offset + len(data)]).hexdigest()}
            for file, offset, data in out]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--files', default=os.path.join(os.environ.get('FMM_WORK', 'work'), 'files'))
    a = ap.parse_args()
    found = writes({name: (Path(a.files) / name).read_bytes() for name in (EXE, ARCHIVE)})
    out = ROOT / 'patches/pausecmd/writes.toml'
    out.write_text('# GENERATED by tools/pausecmd/mkwrites.py - do not commit.\n' + ''.join(
        f'\n[[write]]\nwriter = "{w["writer"]}"\nfile = "{w["file"]}"\noffset = {w["offset"]:#x}\n'
        f'expect_sha256 = "{w["expect_sha256"]}"\ndata = "{w["data"].hex()}"\n' for w in found))
    print(f'{len(found)} writes, {sum(len(w["data"]) for w in found)} bytes -> {out.relative_to(ROOT)}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, sh2asm.AsmError) as e:
        sys.exit(f'mkwrites: {e}')
