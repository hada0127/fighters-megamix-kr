#!/usr/bin/env python3
"""Perform command inputs in a real fight and read which move the game starts (docs/qa/C1b.md).

usage: movetest.py --disc CUE --out FILE.json --cell N [--p2 N] [--tests FILE.json] [--shots DIR] [--core SO] [--system DIR]
  --cell   1P fighter: character-select cell (row x 8 + column, Akira = 0); --p2 the same for the 2P dummy
  --tests  {"name": "input" ...}; default: every input of text/movelist/*.csv without a condition
An input is movelist CSV tokens in hex (61-68 tap, 69-70 hold, 71 '+', 72 P, 73 K, 74 D, 76 or, 77 release). The start is
a VS fight with an idle 2P at the round-start distance, or by prefix: '@near' next to 1P, '@down' after 1P threw the dummy (--throw).
Output per test: the distinct move numbers of the 1P fighter after the input started, in order. The number is the
u16 the training mode compares with its record table (0x06024228: 1P 0x0606551C + 0x50), so a number found in the
records of a game list (tools/pausecmd/movelist.py) names the move."""
import argparse
import ctypes as C
import csv
import glob
import json
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'run'))
import runner  # noqa: E402

UP, DOWN, LEFT, RIGHT = 4, 5, 6, 7
START, CONFIRM = 3, 0
P, K, D = 8, 11, 0                    # libretro ids of Saturn B, C, A (default key config, checked by the P/K/D tests)
MOVE1, HITS1 = 0x0606556C, 0x06065BF2
DIRS = {1: (DOWN, LEFT), 2: (DOWN,), 3: (DOWN, RIGHT), 4: (LEFT,), 5: (RIGHT,), 6: (UP, LEFT), 7: (UP,), 8: (UP, RIGHT)}
HOLD = {0x69: 1, 0x6A: 2, 0x6B: 3, 0x6C: 4, 0x6D: 5, 0x6F: 7, 0x70: 8}
BUTTON = {0x72: P, 0x73: K, 0x74: D}


class Emu:
    def __init__(self, core_path, disc, system, tmp):
        self.core = C.CDLL(core_path)
        self.held = [set(), set()]
        self.fmt, self.frame_data = 0, None
        self.want_video = False
        self.sysdir = runner.fresh_system_dir(system, tmp, disc)
        sysdir_b = C.c_char_p(self.sysdir.encode())

        def env(cmd, data):
            cmd &= 0xffff
            if cmd in (9, 31):
                C.cast(data, C.POINTER(C.c_char_p))[0] = sysdir_b
            elif cmd == 10:
                self.fmt = C.cast(data, C.POINTER(C.c_int))[0]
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
            if data and self.want_video:
                self.frame_data = (C.string_at(data, pitch * h), w, h, pitch)
        self.cbs = [C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)(env),
                    C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)(video),
                    C.CFUNCTYPE(None, C.c_int16, C.c_int16)(lambda l, r: None),
                    C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)(lambda d, n: n),
                    C.CFUNCTYPE(None)(lambda: None),
                    C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)(
                        lambda port, dev, idx, b: int(port < 2 and dev == 1 and b in self.held[port]))]
        c = self.core
        c.retro_set_environment(self.cbs[0])
        c.retro_init()
        for f, cb in zip(('video_refresh', 'audio_sample', 'audio_sample_batch', 'input_poll', 'input_state'),
                         self.cbs[1:]):
            getattr(c, 'retro_set_' + f)(cb)
        c.retro_load_game.argtypes = [C.c_void_p]
        c.retro_load_game.restype = C.c_bool
        c.retro_serialize_size.restype = C.c_size_t
        c.retro_serialize.argtypes = c.retro_unserialize.argtypes = [C.c_void_p, C.c_size_t]
        c.retro_serialize.restype = c.retro_unserialize.restype = C.c_bool
        c.retro_get_memory_data.restype = C.c_void_p
        gi = runner.GameInfo()
        gi.path = disc.encode()
        if not c.retro_load_game(C.byref(gi)):
            raise RuntimeError(f'core could not load {disc}')

    def run(self, n=1):
        for _ in range(n):
            self.core.retro_run()

    def save(self):
        size = self.core.retro_serialize_size()
        buf = C.create_string_buffer(size)
        if not self.core.retro_serialize(buf, size):
            raise RuntimeError('savestate failed')
        return buf

    def load(self, buf):
        if not self.core.retro_unserialize(buf, len(buf)):
            raise RuntimeError('core rejected savestate')

    def read(self, addr, n):
        """n bytes at an even work RAM address (core memory: WRAM-L 1 MB then WRAM-H 1 MB, LE u16)."""
        off = addr - 0x00200000 if addr < 0x06000000 else addr - 0x06000000 + 0x100000
        raw = C.string_at(self.core.retro_get_memory_data(2) + off, n + n % 2)
        return b''.join(raw[i + 1:i + 2] + raw[i:i + 1] for i in range(0, len(raw), 2))[:n]

    def u16(self, addr):
        return struct.unpack('>H', self.read(addr, 2))[0]

    def shot(self, path):
        self.want_video = True
        self.frame_data = None
        self.run(1)
        self.want_video = False
        raw, w, h, pitch = self.frame_data
        runner.to_image(raw, w, h, pitch, self.fmt).save(path)

    def close(self):
        self.core.retro_unload_game()
        self.core.retro_deinit()
        shutil.rmtree(self.sysdir, ignore_errors=True)


def goto_fight(emu, cell, p2):
    """Cold boot -> VS MODE, 1P VS 2P, the two cells -> frame 4100 with both fighters idle."""
    presses = [[1250, 1262, START], [1500, 1512, START], [2431, 2437, DOWN], [2461, 2467, DOWN], [2501, 2511, CONFIRM],
               [2651, 2661, CONFIRM], [2932, 2942, CONFIRM], [3302, 3312, CONFIRM]]
    presses2 = [[2962, 2972, CONFIRM]]
    for lst, target, start in ((presses, cell, 0), (presses2, p2, 7)):
        r, c = target // 8 - start // 8, target % 8 - start % 8
        steps = [DOWN if r > 0 else UP] * abs(r) + [RIGHT if c > 0 else LEFT] * abs(c)
        lst += [[2750 + 16 * i, 2754 + 16 * i, b] for i, b in enumerate(steps)]
    for n in range(4101):
        emu.held[0] = {b for a, e, b in presses if a <= n < e}
        emu.held[1] = {b for a, e, b in presses2 if a <= n < e}
        emu.run()
    emu.held = [set(), set()]


def frames(tokens):
    """Token bytes -> list of (held button set, frame count): a tap is 2 frames, a hold 20 before
    the next token; the last direction stays down while the button after it is pressed."""
    while 0x76 in tokens:                         # 'x or y': take y
        i = tokens.index(0x76)
        tokens = tokens[:i - 1] + tokens[i + 1:]
    out, i = [], 0
    groups = []                                   # tokens joined by '+' are pressed together
    while i < len(tokens):
        g = [tokens[i]]
        while i + 2 < len(tokens) and tokens[i + 1] == 0x71:
            g.append(tokens[i + 2])
            i += 2
        i += 1
        groups.append(g)
    last, hold = set(), False                     # direction still down when a button follows it
    for g in groups:
        if g == [0x77]:
            out.append((set(), 3))
            continue
        dirs = [t for t in g if t not in BUTTON]
        buttons = {BUTTON[t] for t in g if t in BUTTON}
        if dirs:
            hold = dirs[0] in HOLD
            new = set(DIRS[HOLD[dirs[0]] if hold else dirs[0] - 0x60])
            if new == last:
                out.append((set(), 1))            # a repeated direction needs a release
            last = new
            if not buttons:
                out.append((last, 20 if hold else 2))
                if UP in last and not hold:
                    out.append((set(), 2))        # hop first, the button comes in the air
        if buttons:
            out += [(last | buttons, 4), (last if hold else set(), 16 if dirs and hold else 2)]
            if not hold:
                last = set()
    return out


def near_state(emu, state):
    """The state after 1P walked up to the dummy."""
    emu.load(state)
    for held, n in (({RIGHT}, 150), (set(), 12)):
        emu.held[0] = held
        emu.run(n)
    return emu.save()


def after(emu, states, text):
    """The state when the input is over and 1P stands again."""
    perform(emu, states, text, tail=300)
    emu.run(2)
    return emu.save()


def perform(emu, states, text, shot=None, tail=70):
    """Load the start state, do the input, return the distinct move numbers that follow."""
    prefix, _, rest = text.partition(' ') if text.startswith('@') else ('', '', text)
    emu.load(states[prefix])
    emu.held = [set(), set()]
    idle, back = emu.u16(MOVE1), 0
    seen = [idle]
    for held, n in frames(bytes.fromhex(rest)):
        emu.held[0] = held
        for _ in range(n):
            emu.run()
            if emu.u16(MOVE1) != seen[-1]:
                seen.append(emu.u16(MOVE1))
    emu.held[0] = set()
    for _ in range(tail):
        emu.run()
        if emu.u16(MOVE1) != seen[-1]:
            seen.append(emu.u16(MOVE1))
        back = back + 1 if seen[-1] == idle and len(seen) > 1 else 0
        if back == 8:                             # standing again: the move is over
            break
    if shot:
        emu.shot(shot)
    return seen


def default_tests():
    out = {}
    for path in sorted(glob.glob(os.path.join(HERE, '..', '..', 'text', 'movelist', '*.csv'))):
        with open(path, encoding='utf-8', newline='') as f:
            for r in csv.DictReader(f):
                if r['source'] == 'game' and not r['condition']:
                    out.setdefault(r['input'], r['input'])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--disc', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--cell', type=int, required=True)
    ap.add_argument('--p2', type=int, default=7)
    ap.add_argument('--tests')
    ap.add_argument('--setup', help='input done once before all tests, e.g. the one that breaks armour')
    ap.add_argument('--throw', default='@near 72 71 74', help='input before the @down tests')
    ap.add_argument('--shots')
    ap.add_argument('--core', default=os.environ.get('FMM_CORE'))
    ap.add_argument('--system', default=os.environ.get('FMM_SYSTEM'))
    a = ap.parse_args()
    tests = json.load(open(a.tests)) if a.tests else default_tests()
    if a.shots:
        os.makedirs(a.shots, exist_ok=True)
    emu = Emu(a.core, a.disc, a.system, os.path.dirname(os.path.abspath(a.out)))
    try:
        goto_fight(emu, a.cell, a.p2)
        far = emu.save()
        if a.setup:
            far = after(emu, {'': far}, a.setup)
        states = {'': far, '@near': near_state(emu, far)}
        states['@down'] = after(emu, states, a.throw)
        chars = emu.read(0x060E103C, 2)
        res = {'cell': a.cell, 'char': chars[0], 'p2': chars[1], 'tests': {}}
        for name, text in tests.items():
            shot = os.path.join(a.shots, name.replace(' ', '_') + '.png') if a.shots else None
            res['tests'][name] = [f'{m:04x}' for m in perform(emu, states, text, shot)]
    finally:
        emu.close()
    with open(a.out, 'w') as f:
        json.dump(res, f, indent=1)
    print(f"char {res['char']} vs {res['p2']}: {len(res['tests'])} tests -> {a.out}")


if __name__ == '__main__':
    main()
