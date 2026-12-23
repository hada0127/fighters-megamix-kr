#!/usr/bin/env python3
"""Run a scenario on the mednafen_saturn libretro core and save screenshots (port of survey krrun.py).

usage: runner.py --disc CUE --scenario JSON --out DIR [--core SO] [--system DIR]
  --core   default $FMM_CORE      (mednafen_saturn_libretro.so)
  --system default $FMM_SYSTEM    (dir with sega_101.bin and mpr-17933.bin)

Scenario JSON:
  {"end": N,                         last frame to run (frames 0..N)
   "presses": [[start, end, id]..],  pad 1 button id held for start <= frame < end
                                     (libretro ids: 0=B confirm, 3=START, 4-7=up/down/left/right)
   "shots": {"<frame>": "WxH"|null}, save PNG of that frame; a size string is checked
   "states": [frame..],              optional: save a savestate after that frame
   "load": "path.state"}             optional: start from a savestate instead of a cold boot

Writes <out>/fNNNNNN_WxH.png, <out>/sNNNNNN.state and <out>/result.json.
Every run uses a fresh system dir (BIOS copy, empty backup RAM), so a cold boot never sees old saves.
Exit 0 when every shot was taken at its expected size; otherwise exit 1 with one line on stderr."""
import argparse
import ctypes as C
import hashlib
import json
import os
import shutil
import sys
import tempfile

BIOS = ('sega_101.bin', 'mpr-17933.bin')
# The core sets the Saturn clock from host time by default, and the game's fight AI reads it, so fights
# differ run to run. Turn that off and give the clock a fixed start (SMPC RTC file: valid flag, then BCD
# year 1996, weekday<<4|month 0x66, day 01, 12:00:00, 4 zero bytes).
CORE_OPTIONS = {b'beetle_saturn_autortc': b'disabled'}
FIXED_RTC = bytes.fromhex('011996660112000000000000')
PIXEL_MODES = {1: 'BGRX', 2: 'BGR;16'}  # RETRO_PIXEL_FORMAT_XRGB8888, RGB565


def load_scenario(path):
    """Scenario dict with int frame keys; raises ValueError on a malformed file."""
    with open(path) as f:
        s = json.load(f)
    end = s.get('end')
    if not isinstance(end, int) or end < 0:
        raise ValueError('end must be a non-negative int')
    presses = s.get('presses', [])
    if not all(isinstance(p, list) and len(p) == 3 and all(isinstance(v, int) for v in p) for p in presses):
        raise ValueError('presses must be [[start, end, button_id], ..]')
    shots = {int(k): v for k, v in s.get('shots', {}).items()}
    states = s.get('states', [])
    for n in list(shots) + states:
        if not 0 <= n <= end:
            raise ValueError(f'frame {n} outside 0..{end}')
    return {'end': end, 'presses': presses, 'shots': shots, 'states': states, 'load': s.get('load')}


def pressed(presses, frame, button):
    return any(a <= frame < b and button == k for a, b, k in presses)


def to_image(raw, w, h, pitch, pixel_format):
    from PIL import Image
    return Image.frombuffer('RGB', (w, h), raw, 'raw', PIXEL_MODES[pixel_format], pitch, 1)


def check_shots(scenario, shots_taken):
    """None if every requested shot exists at its expected size, else a one-line reason."""
    taken = {s['frame']: f"{s['width']}x{s['height']}" for s in shots_taken}
    for n, size in sorted(scenario['shots'].items()):
        if n not in taken:
            return f'no frame output at shot frame {n}'
        if size and taken[n] != size:
            return f'frame {n} is {taken[n]}, expected {size}'
    return None


def fresh_system_dir(bios_dir, parent, disc):
    """Temp dir with the BIOS and a fixed-clock RTC file named after the disc, as the core expects."""
    d = tempfile.mkdtemp(prefix='fmm-sys-', dir=parent)
    for f in BIOS:
        shutil.copy(os.path.join(bios_dir, f), d)
    stem = os.path.splitext(os.path.basename(disc))[0]
    with open(os.path.join(d, stem + '.smpc'), 'wb') as f:
        f.write(FIXED_RTC)
    return d


class Variable(C.Structure):
    _fields_ = [('key', C.c_char_p), ('value', C.c_char_p)]


class GameInfo(C.Structure):
    _fields_ = [('path', C.c_char_p), ('data', C.c_void_p), ('size', C.c_size_t), ('meta', C.c_char_p)]


def run(core_path, disc, sysdir, scenario, out):
    """Run the scenario on the core; returns (geometry changes, shots taken, states saved)."""
    core = C.CDLL(core_path)
    sysdir_b = C.c_char_p(sysdir.encode())
    st = {'fmt': 0, 'geo': None, 'frame': 0}
    geometry, shots, states = [], [], []

    def env(cmd, data):
        cmd &= 0xffff
        if cmd in (9, 31):  # GET_SYSTEM_DIRECTORY, GET_SAVE_DIRECTORY
            C.cast(data, C.POINTER(C.c_char_p))[0] = sysdir_b
            return True
        if cmd == 10:  # SET_PIXEL_FORMAT
            st['fmt'] = C.cast(data, C.POINTER(C.c_int))[0]
            return True
        if cmd == 15:  # GET_VARIABLE
            var = C.cast(data, C.POINTER(Variable))[0]
            if var.key in CORE_OPTIONS:
                var.value = CORE_OPTIONS[var.key]
                return True
            return False
        if cmd == 3:  # GET_CAN_DUPE
            C.cast(data, C.POINTER(C.c_bool))[0] = True
            return True
        if cmd == 17:  # GET_VARIABLE_UPDATE
            C.cast(data, C.POINTER(C.c_bool))[0] = False
            return True
        if cmd == 52:  # GET_INPUT_BITMASKS -> not supported
            C.cast(data, C.POINTER(C.c_uint))[0] = 0
            return True
        return False

    def video(data, w, h, pitch):
        if not data:
            return
        n = st['frame']
        if st['geo'] != (w, h):
            st['geo'] = (w, h)
            geometry.append({'frame': n, 'width': w, 'height': h})
        if n in scenario['shots']:
            path = os.path.join(out, f'f{n:06d}_{w}x{h}.png')
            to_image(C.string_at(data, pitch * h), w, h, pitch, st['fmt']).save(path)
            with open(path, 'rb') as f:
                digest = hashlib.sha256(f.read()).hexdigest()
            shots.append({'frame': n, 'width': w, 'height': h, 'file': os.path.basename(path), 'sha256': digest})

    def input_state(port, device, index, button):
        return int(port == 0 and device == 1 and pressed(scenario['presses'], st['frame'], button))

    cbs = [C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)(env),
           C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)(video),
           C.CFUNCTYPE(None, C.c_int16, C.c_int16)(lambda l, r: None),
           C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)(lambda d, n: n),
           C.CFUNCTYPE(None)(lambda: None),
           C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)(input_state)]
    core.retro_set_environment(cbs[0])
    core.retro_init()
    core.retro_set_video_refresh(cbs[1])
    core.retro_set_audio_sample(cbs[2])
    core.retro_set_audio_sample_batch(cbs[3])
    core.retro_set_input_poll(cbs[4])
    core.retro_set_input_state(cbs[5])
    core.retro_load_game.argtypes = [C.c_void_p]
    core.retro_load_game.restype = C.c_bool
    core.retro_serialize_size.restype = C.c_size_t
    core.retro_serialize.argtypes = core.retro_unserialize.argtypes = [C.c_void_p, C.c_size_t]
    core.retro_serialize.restype = core.retro_unserialize.restype = C.c_bool
    gi = GameInfo()
    gi.path = disc.encode()
    if not core.retro_load_game(C.byref(gi)):
        raise RuntimeError(f'core could not load {disc}')
    try:
        if scenario['load']:
            st['frame'] = -1
            core.retro_run()  # the core needs one frame before it accepts a state
            with open(scenario['load'], 'rb') as f:
                b = f.read()
            if not core.retro_unserialize(b, len(b)):
                raise RuntimeError(f"core rejected savestate {scenario['load']}")
        for n in range(scenario['end'] + 1):
            st['frame'] = n
            core.retro_run()
            if n in scenario['states']:
                size = core.retro_serialize_size()
                buf = C.create_string_buffer(size)
                if not core.retro_serialize(buf, size):
                    raise RuntimeError(f'savestate failed at frame {n}')
                name = f's{n:06d}.state'
                with open(os.path.join(out, name), 'wb') as f:
                    f.write(buf.raw)
                states.append({'frame': n, 'file': name})
    finally:
        core.retro_unload_game()
        core.retro_deinit()
    return geometry, shots, states


def main():
    ap = argparse.ArgumentParser(description='Run a libretro Saturn scenario and save screenshots.')
    ap.add_argument('--disc', required=True)
    ap.add_argument('--scenario', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--core', default=os.environ.get('FMM_CORE'))
    ap.add_argument('--system', default=os.environ.get('FMM_SYSTEM'))
    a = ap.parse_args()
    if not a.core or not a.system:
        sys.exit('runner: FAIL set --core/$FMM_CORE and --system/$FMM_SYSTEM')
    os.makedirs(a.out, exist_ok=True)
    result = {'disc': os.path.abspath(a.disc), 'scenario': os.path.abspath(a.scenario),
              'geometry': [], 'shots': [], 'states': [], 'error': None}
    sysdir = None
    try:
        scenario = load_scenario(a.scenario)
        if not os.path.isfile(a.disc):
            raise OSError(f'no disc file {a.disc}')  # the core would boot the BIOS alone
        sysdir = fresh_system_dir(a.system, a.out, a.disc)
        result['geometry'], result['shots'], result['states'] = run(a.core, a.disc, sysdir, scenario, a.out)
        result['error'] = check_shots(scenario, result['shots'])
    except (OSError, ValueError, RuntimeError) as e:
        result['error'] = str(e)
    finally:
        if sysdir:
            shutil.rmtree(sysdir, ignore_errors=True)
    result['exit_code'] = 1 if result['error'] else 0
    with open(os.path.join(a.out, 'result.json'), 'w') as f:
        json.dump(result, f, indent=1)
    if result['error']:
        sys.exit(f"runner: FAIL {result['error']}")
    print(f"OK {len(result['shots'])} shots -> {a.out}")


if __name__ == '__main__':
    main()
