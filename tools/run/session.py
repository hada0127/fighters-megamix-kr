#!/usr/bin/env python3
"""Interactive session on the mednafen_saturn core for QA scripts: step, two pads, RAM read/poke, states, audio, SRAM.

One Session per process (the core keeps global state). Pads are sets of libretro button ids:
0=B confirm, 8=A, 1=Y, 9=X, 3=START, 4-7=up/down/left/right. RAM addresses are Saturn work RAM (high
0x06000000-, low 0x00200000-).
A poke changes only the emulated RAM of this run; it proves that a screen can be shown, not that play reaches it."""
import ctypes as C
import hashlib
import os
import shutil

import runner

SYSTEM_RAM, SAVE_RAM = 2, 0
RAM = {0x06: (0x06000000, 0x100000), 0x00: (0x00200000, 0)}  # address >> 24: (base, offset in the core's RAM block)


class Session:
    def __init__(self, disc, out, core=None, bios=None, sram=None):
        """sram = bytes of a backup RAM image (from save()), None = no save file."""
        self.out, self.frame, self.pads = out, 0, (set(), set())
        self.geo, self.last, self.fmt = None, None, 0
        self.audio, self.audio_frames, self.loud = hashlib.sha256(), 0, 0
        os.makedirs(out, exist_ok=True)
        self.sysdir = runner.fresh_system_dir(bios or os.environ['FMM_SYSTEM'], out, disc)
        self.core = core = C.CDLL(core or os.environ['FMM_CORE'])
        self._cbs = [C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)(self._env),
                     C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)(self._video),
                     C.CFUNCTYPE(None, C.c_int16, C.c_int16)(lambda l, r: None),
                     C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)(self._sound),
                     C.CFUNCTYPE(None)(lambda: None),
                     C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)(self._input)]
        core.retro_set_environment(self._cbs[0])
        core.retro_init()
        for f, cb in zip(('video_refresh', 'audio_sample', 'audio_sample_batch', 'input_poll', 'input_state'),
                         self._cbs[1:]):
            getattr(core, 'retro_set_' + f)(cb)
        core.retro_load_game.argtypes, core.retro_load_game.restype = [C.c_void_p], C.c_bool
        core.retro_serialize_size.restype = core.retro_get_memory_size.restype = C.c_size_t
        core.retro_serialize.argtypes = core.retro_unserialize.argtypes = [C.c_void_p, C.c_size_t]
        core.retro_serialize.restype = core.retro_unserialize.restype = C.c_bool
        core.retro_get_memory_data.restype = C.c_void_p
        gi = runner.GameInfo()
        gi.path = disc.encode()
        if not core.retro_load_game(C.byref(gi)):
            raise RuntimeError(f'core could not load {disc}')
        if sram is not None:
            C.memmove(core.retro_get_memory_data(SAVE_RAM), sram, len(sram))

    def _env(self, cmd, data):
        cmd &= 0xffff
        if cmd in (9, 31):
            C.cast(data, C.POINTER(C.c_char_p))[0] = self.sysdir.encode()
        elif cmd == 10:
            self.fmt = C.cast(data, C.POINTER(C.c_int))[0]
        elif cmd == 15:
            var = C.cast(data, C.POINTER(runner.Variable))[0]
            if var.key not in runner.CORE_OPTIONS:
                return False
            var.value = runner.CORE_OPTIONS[var.key]
        elif cmd in (3, 17):
            C.cast(data, C.POINTER(C.c_bool))[0] = cmd == 3
        else:
            return False
        return True

    def _video(self, data, w, h, pitch):
        if data:
            self.last = (C.string_at(data, pitch * h) if self.keep else None, w, h, pitch)

    def _sound(self, data, n):
        raw = C.string_at(data, n * 4)
        self.audio.update(raw)
        self.audio_frames += n
        self.loud += any(raw)
        return n

    def _input(self, port, device, index, button):
        return int(port < 2 and device == 1 and button in self.pads[port])

    def step(self, n=1, p1=(), p2=()):
        """Run n frames with these buttons held; the picture of the last one is kept for image()."""
        self.pads = (set(p1), set(p2))
        for i in range(n):
            self.keep = i == n - 1
            self.core.retro_run()
            self.frame += 1

    def tap(self, button, wait=20, port=0, hold=6):
        """Press one button on one pad for hold frames, then release for wait frames."""
        pads = [(), ()]
        pads[port] = (button,)
        self.step(hold, *pads)
        self.step(wait)

    def image(self):
        raw, w, h, pitch = self.last
        return runner.to_image(raw, w, h, pitch, self.fmt)

    def shot(self, name):
        path = os.path.join(self.out, f'{name}.png')
        self.image().save(path)
        return path

    def _ram(self):
        return self.core.retro_get_memory_data(SYSTEM_RAM)

    @staticmethod
    def _at(addr):
        base, offset = RAM[addr >> 24]
        return addr - base + offset

    def read(self, addr, n):
        """Big-endian bytes; the core stores work RAM as native 16-bit words."""
        a = self._at(addr)
        raw = C.string_at(self._ram() + (a & ~1), (n + (a & 1) + 1) & ~1)
        be = bytes(raw[i ^ 1] for i in range(len(raw)))
        return be[a & 1:(a & 1) + n]

    def u8(self, addr):
        return self.read(addr, 1)[0]

    def u16(self, addr):
        return int.from_bytes(self.read(addr, 2), 'big')

    def u32(self, addr):
        return int.from_bytes(self.read(addr, 4), 'big')

    def poke(self, addr, data):
        for i, b in enumerate(data):
            C.memset(self._ram() + ((self._at(addr) + i) ^ 1), b, 1)

    def state(self):
        buf = C.create_string_buffer(self.core.retro_serialize_size())
        if not self.core.retro_serialize(buf, len(buf)):
            raise RuntimeError('savestate failed')
        return buf.raw

    def restore(self, state):
        if not self.core.retro_unserialize(state, len(state)):
            raise RuntimeError('core rejected savestate')

    def save(self):
        """Backup RAM image."""
        return C.string_at(self.core.retro_get_memory_data(SAVE_RAM), self.core.retro_get_memory_size(SAVE_RAM))

    def close(self):
        self.core.retro_unload_game()
        self.core.retro_deinit()
        shutil.rmtree(self.sysdir, ignore_errors=True)
