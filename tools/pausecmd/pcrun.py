#!/usr/bin/env python3
"""tools/run/runner.py with a second pad and RAM reads, for the pause move-list checks (docs/qa/C1a.md).

usage: pcrun.py --disc CUE --scenario JSON --out DIR [--core SO] [--system DIR]
Scenario keys are runner.py's, plus:
  "presses2": [[start, end, id]..]   pad 2 button windows (same ids as pad 1)
  "peek": {"<frame>": [[addr, len]..]}  read Saturn memory after that frame (WRAM-H 0x06000000-,
                                     WRAM-L 0x00200000-); result.json "peeks" {frame: {addr: hex}}
Exit codes and files as runner.py."""
import argparse
import ctypes as C
import hashlib
import json
import os
import shutil
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'run'))
import runner  # noqa: E402

RAM = {('MAIN', 'WorkRAMH'): 0x06000000, ('MAIN', 'WorkRAML'): 0x00200000}


def ram_blocks(state):
    """{base: big-endian bytes} of both work RAMs in a Mednafen savestate (stored as LE u16)."""
    out, p = {}, 32
    while p + 36 <= len(state):
        section = state[p:p + 32].split(b'\0')[0].decode('latin1')
        size = struct.unpack_from('<I', state, p + 32)[0]
        p += 36
        end = p + size
        while p < end:
            n = state[p]
            key = state[p + 1:p + 1 + n].decode('latin1')
            sz = struct.unpack_from('<I', state, p + 1 + n)[0]
            p += 5 + n
            if (section, key) in RAM:
                b = bytearray(state[p:p + sz])
                b[0::2], b[1::2] = state[p + 1:p + sz:2], state[p:p + sz:2]
                out[RAM[section, key]] = bytes(b)
            p += sz
    return out


def read(blocks, addr, n):
    for base, b in blocks.items():
        if base <= addr and addr + n <= base + len(b):
            return b[addr - base:addr - base + n]
    raise ValueError(f'address {addr:#x} not in work RAM')


def run(core_path, disc, sysdir, sc, out):
    core = C.CDLL(core_path)
    sysdir_b = C.c_char_p(sysdir.encode())
    st = {'fmt': 0, 'frame': 0}
    shots, peeks = [], {}

    def env(cmd, data):
        cmd &= 0xffff
        if cmd in (9, 31):
            C.cast(data, C.POINTER(C.c_char_p))[0] = sysdir_b
        elif cmd == 10:
            st['fmt'] = C.cast(data, C.POINTER(C.c_int))[0]
        elif cmd == 15:
            var = C.cast(data, C.POINTER(runner.Variable))[0]
            if var.key not in runner.CORE_OPTIONS:
                return False
            var.value = runner.CORE_OPTIONS[var.key]
        elif cmd in (3, 17):
            C.cast(data, C.POINTER(C.c_bool))[0] = cmd == 3
        elif cmd == 52:
            C.cast(data, C.POINTER(C.c_uint))[0] = 0
        else:
            return False
        return True

    def video(data, w, h, pitch):
        n = st['frame']
        if data and n in sc['shots']:
            path = os.path.join(out, f'f{n:06d}_{w}x{h}.png')
            runner.to_image(C.string_at(data, pitch * h), w, h, pitch, st['fmt']).save(path)
            with open(path, 'rb') as f:
                shots.append({'frame': n, 'width': w, 'height': h, 'file': os.path.basename(path),
                              'sha256': hashlib.sha256(f.read()).hexdigest()})

    def input_state(port, device, index, button):
        presses = (sc['presses'], sc['presses2'])[port] if port < 2 and device == 1 else ()
        return int(runner.pressed(presses, st['frame'], button))

    cbs = [C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)(env),
           C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)(video),
           C.CFUNCTYPE(None, C.c_int16, C.c_int16)(lambda l, r: None),
           C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)(lambda d, n: n),
           C.CFUNCTYPE(None)(lambda: None),
           C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)(input_state)]
    core.retro_set_environment(cbs[0])
    core.retro_init()
    for f, cb in zip(('video_refresh', 'audio_sample', 'audio_sample_batch', 'input_poll', 'input_state'), cbs[1:]):
        getattr(core, 'retro_set_' + f)(cb)
    core.retro_load_game.argtypes = [C.c_void_p]
    core.retro_load_game.restype = C.c_bool
    core.retro_serialize_size.restype = C.c_size_t
    core.retro_serialize.argtypes = core.retro_unserialize.argtypes = [C.c_void_p, C.c_size_t]
    core.retro_serialize.restype = core.retro_unserialize.restype = C.c_bool
    gi = runner.GameInfo()
    gi.path = disc.encode()
    if not core.retro_load_game(C.byref(gi)):
        raise RuntimeError(f'core could not load {disc}')
    try:
        if sc['load']:
            st['frame'] = -1
            core.retro_run()
            with open(sc['load'], 'rb') as f:
                b = f.read()
            if not core.retro_unserialize(b, len(b)):
                raise RuntimeError(f"core rejected savestate {sc['load']}")
        for n in range(sc['end'] + 1):
            st['frame'] = n
            core.retro_run()
            if n in sc['states'] or n in sc['peek']:
                size = core.retro_serialize_size()
                buf = C.create_string_buffer(size)
                if not core.retro_serialize(buf, size):
                    raise RuntimeError(f'savestate failed at frame {n}')
                if n in sc['states']:
                    with open(os.path.join(out, f's{n:06d}.state'), 'wb') as f:
                        f.write(buf.raw)
                if n in sc['peek']:
                    blocks = ram_blocks(buf.raw)
                    peeks[n] = {f'{a:08x}': read(blocks, a, k).hex() for a, k in sc['peek'][n]}
    finally:
        core.retro_unload_game()
        core.retro_deinit()
    return shots, peeks


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--disc', required=True)
    ap.add_argument('--scenario', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--core', default=os.environ.get('FMM_CORE'))
    ap.add_argument('--system', default=os.environ.get('FMM_SYSTEM'))
    a = ap.parse_args()
    if not a.core or not a.system:
        sys.exit('pcrun: FAIL set --core/$FMM_CORE and --system/$FMM_SYSTEM')
    os.makedirs(a.out, exist_ok=True)
    result = {'disc': os.path.abspath(a.disc), 'scenario': os.path.abspath(a.scenario),
              'shots': [], 'peeks': {}, 'error': None}
    sysdir = None
    try:
        sc = runner.load_scenario(a.scenario)
        with open(a.scenario) as f:
            raw = json.load(f)
        sc['presses2'] = raw.get('presses2', [])
        sc['peek'] = {int(k): v for k, v in raw.get('peek', {}).items()}
        if not os.path.isfile(a.disc):
            raise OSError(f'no disc file {a.disc}')
        sysdir = runner.fresh_system_dir(a.system, a.out, a.disc)
        result['shots'], result['peeks'] = run(a.core, a.disc, sysdir, sc, a.out)
        result['error'] = runner.check_shots(sc, result['shots'])
    except (OSError, ValueError, RuntimeError) as e:
        result['error'] = str(e)
    finally:
        if sysdir:
            shutil.rmtree(sysdir, ignore_errors=True)
    result['exit_code'] = 1 if result['error'] else 0
    with open(os.path.join(a.out, 'result.json'), 'w') as f:
        json.dump(result, f, indent=1)
    if result['error']:
        sys.exit(f"pcrun: FAIL {result['error']}")
    print(f"OK {len(result['shots'])} shots -> {a.out}")


if __name__ == '__main__':
    main()
