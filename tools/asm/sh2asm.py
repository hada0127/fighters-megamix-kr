#!/usr/bin/env python3
"""SH-2 "annotated hex" assembler (decision D11, task A2): every instruction is written as its
16-bit opcode in hex followed by the intended mnemonic; capstone disassembles each opcode at its
address and the text must match, so a wrong hex digit fails the build instead of shipping.

Source format (one item per line, ';' starts a comment):
  .org 0x06036760           next byte goes to this SH-2 address (starts a new segment)
  .long 0x0602A8D4          32-bit big-endian data, not disassembled (.word = 16-bit)
  d103  mov.l 0x603677c,r1  opcode + mnemonic exactly as capstone prints it
Numbers in the mnemonic compare by value (0x0603677C == 0x603677c); spaces are ignored.
PC-relative branch and mov.l/mov.w targets are written as absolute addresses, as capstone does.

usage: sh2asm.py SRC.s     prints "ADDR HEX" per segment; exit 1 with a one-line cause on error
Needs capstone 5 (pip install capstone)."""
import re
import sys

import capstone

_MD = capstone.Cs(capstone.CS_ARCH_SH, capstone.CS_MODE_SH2 | capstone.CS_MODE_BIG_ENDIAN)
_NUM = re.compile(r'-?0x[0-9a-f]+|-?\d+')


class AsmError(Exception):
    pass


def _norm(text):
    """Lowercase, no spaces, every number as decimal."""
    t = text.lower().replace(' ', '').replace('\t', '')
    return _NUM.sub(lambda m: str(int(m.group(), 0)), t)


def disasm(op, addr):
    """capstone text of one opcode at addr, or None if it is not a valid SH-2 instruction."""
    ins = next(_MD.disasm(op.to_bytes(2, 'big'), addr), None)
    return None if ins is None else f'{ins.mnemonic} {ins.op_str}'.strip()


def assemble(text):
    """Return [(addr, bytes)] segments; raise AsmError naming the line on any mismatch."""
    segs, addr = [], None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split(';', 1)[0].strip()
        if not line:
            continue
        head, _, rest = line.partition(' ')
        rest = rest.strip()
        try:
            if head == '.org':
                addr = int(rest, 0)
                segs.append((addr, bytearray()))
                continue
            if addr is None:
                raise AsmError('no .org before first item')
            if head in ('.long', '.word'):
                size = 4 if head == '.long' else 2
                if addr % size:
                    raise AsmError(f'{head} at unaligned address {addr:#010x}')
                data = (int(rest, 0) & (1 << 8 * size) - 1).to_bytes(size, 'big')
            else:
                if not re.fullmatch(r'[0-9a-fA-F]{4}', head):
                    raise AsmError(f'expected 4 hex digits, got {head!r}')
                if addr % 2:
                    raise AsmError(f'instruction at odd address {addr:#010x}')
                op = int(head, 16)
                got = disasm(op, addr)
                if got is None:
                    raise AsmError(f'{head} is not a valid SH-2 instruction')
                if _norm(got) != _norm(rest):
                    raise AsmError(f'{head} disassembles to "{got}", source says "{rest}"')
                data = op.to_bytes(2, 'big')
        except (ValueError, AsmError) as e:
            raise AsmError(f'line {n}: {e}') from None
        segs[-1][1].extend(data)
        addr += len(data)
    return [(a, bytes(b)) for a, b in segs]


def main(argv):
    if len(argv) != 2:
        sys.exit('usage: sh2asm.py SRC.s')
    try:
        with open(argv[1]) as f:
            segs = assemble(f.read())
    except (OSError, AsmError) as e:
        print(f'sh2asm: {argv[1]}: {e}', file=sys.stderr)
        return 1
    for a, b in segs:
        print(f'{a:08x} {b.hex()}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
