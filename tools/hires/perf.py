#!/usr/bin/env python3
"""Gate G2 criterion 4 (task P1): fight speed and game-side progress of one disc from a savestate.

usage: perf.py --disc CUE --start STATE --frames N --out JSON [--trace]
  Loads STATE (a tools/run/runner.py savestate at fight time, no buttons pressed afterwards) and runs
  N frames unthrottled through runner.py, so core, core options and clock are the runner's.
  default  wall-clock seconds of the N retro_run calls (load and the core's warm-up frame excluded),
           plus this process's CPU seconds over the same calls (less sensitive to other load)
  --trace  instead, after every frame: VDP1 EDSR (savestate, bit 0 BEF = the frame drawn before the
           last swap was finished) and the round timer word at 0x060E106A (counts down 1 per game
           frame, display = value / 64 s). Slower: never time a --trace run.
Writes {"disc", "start", "frames", "seconds", "cpu_seconds"} or {..., "edsr": [...], "timer": [...]} to JSON.
Needs $FMM_CORE and $FMM_SYSTEM like runner.py."""
import argparse
import ctypes as C
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'run'))
sys.path.insert(0, HERE)
import runner  # noqa: E402
from mstate import var_offsets  # noqa: E402

TIMER = 0x060E106A


def ram_word(core, addr):
    """Big-endian SH-2 word of high work RAM from retro_get_memory_data(2) (LWRAM 1MB, HWRAM 1MB, LE u16)."""
    base = C.cast(core.retro_get_memory_data(2), C.POINTER(C.c_uint16))
    return base[(0x100000 + (addr & 0xFFFFF)) >> 1]


def edsr(core, where):
    size = core.retro_serialize_size()
    buf = C.create_string_buffer(size)
    if not core.retro_serialize(buf, size):
        raise RuntimeError('serialize failed')
    if not where:
        where.append(var_offsets(buf.raw)[('VDP1', 'EDSR')][0])
    return buf.raw[where[0]]


def run(core_path, disc, sysdir, start, frames, trace):
    """Run through runner.run with a proxy core that observes every retro_run after the state load."""
    real = C.CDLL(core_path)
    real.retro_get_memory_data.restype = C.c_void_p
    st = {'calls': 0, 't0': None, 't1': None, 'c0': None, 'c1': None, 'edsr': [], 'timer': [], 'where': []}

    def retro_run():
        st['calls'] += 1
        if st['calls'] == 2:  # call 1 is the core's warm-up frame before the state load
            st['t0'], st['c0'] = time.perf_counter(), time.process_time()
        real.retro_run()
        if st['calls'] >= 2:
            if trace:
                st['edsr'].append(edsr(real, st['where']))
                st['timer'].append(ram_word(real, TIMER))
            if st['calls'] == frames + 1:
                st['t1'], st['c1'] = time.perf_counter(), time.process_time()

    class Proxy:
        def __getattr__(self, name):
            return retro_run if name == 'retro_run' else getattr(real, name)

    saved = C.CDLL
    C.CDLL = lambda path: Proxy()
    try:
        runner.run(core_path, disc, sysdir, {'end': frames - 1, 'presses': [], 'shots': {}, 'states': [],
                                             'load': start}, sysdir)
    finally:
        C.CDLL = saved
    if st['t1'] is None:
        raise RuntimeError(f'ran {st["calls"] - 1} frames, expected {frames}')
    return st


def main():
    ap = argparse.ArgumentParser(description='Fight speed / progress of one disc (G2 criterion 4).')
    ap.add_argument('--disc', required=True)
    ap.add_argument('--start', required=True)
    ap.add_argument('--frames', type=int, required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--trace', action='store_true')
    a = ap.parse_args()
    core, system = os.environ.get('FMM_CORE'), os.environ.get('FMM_SYSTEM')
    if not core or not system:
        sys.exit('perf: set $FMM_CORE and $FMM_SYSTEM')
    sysdir = runner.fresh_system_dir(system, os.path.dirname(os.path.abspath(a.out)), a.disc)
    try:
        st = run(core, a.disc, sysdir, a.start, a.frames, a.trace)
    finally:
        shutil.rmtree(sysdir, ignore_errors=True)
    res = {'disc': os.path.abspath(a.disc), 'start': os.path.abspath(a.start), 'frames': a.frames}
    if a.trace:
        res |= {'edsr': st['edsr'], 'timer': st['timer']}
    else:
        res['seconds'], res['cpu_seconds'] = st['t1'] - st['t0'], st['c1'] - st['c0']
    with open(a.out, 'w') as f:
        json.dump(res, f)
    print(f'{a.out}: ' + (f'{res["seconds"]:.2f} s' if not a.trace else f'{len(st["edsr"])} frames traced'))


if __name__ == '__main__':
    main()
