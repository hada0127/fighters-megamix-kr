#!/usr/bin/env python3
"""Two-pass SH-2 encoder for tools/pausecmd/pausecmd.src -> annotated hex.
mkwrites.py calls assemble() at build time; the command line writes the same text to a file for
reading. The mnemonics in that text are capstone's reading of the encoded words, so tools/asm/sh2asm.py, which mkwrites.py
runs on it, only proves that every word is a valid instruction - not that it is the one the source asked for. That the
routines do what the source says is shown by the emulator checks (check32.py, check_modes.py, check_training.py).
usage: sh2enc.py SRC OUT.s   (prints label addresses)
Source lines: 'label:', '.org ADDR', '.long VALUE|label', '.word V', '.align4', 'instr ; comment',
Label operands: mov.l/mov.w @label,Rn; bt/bf/bra/bsr label.
Only the instruction forms pausecmd.src uses are supported."""
import re, sys, capstone
md = capstone.Cs(capstone.CS_ARCH_SH, capstone.CS_MODE_SH2 | capstone.CS_MODE_BIG_ENDIAN)
R = lambda s: int(s.strip().lower().lstrip('r'))
def imm(s, labels):
    s = s.strip().lstrip('#')
    return labels[s] if s in labels else int(s, 0)
def enc(ins, pc, L):
    ins = re.sub(r'\s+', ' ', ins.strip()); low = ins.lower()
    op, _, args = ins.partition(' '); op = op.lower(); a = [x.strip() for x in re.split(r',(?![^()]*\))', args)] if args else []
    def s8(v):
        assert -128 <= v <= 127, (ins, v); return v & 0xFF
    if op in ('rts', 'nop', 'clrt', 'sett'):
        return {'rts': 0x000B, 'nop': 0x0009, 'clrt': 0x0008, 'sett': 0x0018}[op]
    if op == 'sts.l' and low.endswith('pr,@-r15'): return 0x4F22
    if op == 'lds.l' and low.endswith('@r15+,pr'): return 0x4F26
    if op in ('jsr', 'jmp'): return (0x400B if op == 'jsr' else 0x402B) | R(a[0].lstrip('@')) << 8
    if op in ('bt', 'bf', 'bt/s', 'bf/s'):
        d = (L[a[0]] - pc - 4) // 2; return {'bt': 0x8900, 'bf': 0x8B00, 'bt/s': 0x8D00, 'bf/s': 0x8F00}[op] | s8(d)
    if op in ('bra', 'bsr'):
        d = (L[a[0]] - pc - 4) // 2; assert -2048 <= d < 2048; return (0xA000 if op == 'bra' else 0xB000) | (d & 0xFFF)
    one = {'shll': 0x4000, 'shll2': 0x4008, 'shll8': 0x4018, 'shlr': 0x4001, 'shlr2': 0x4009, 'shlr8': 0x4019,
           'cmp/pl': 0x4015, 'cmp/pz': 0x4011, 'dt': 0x4010}
    if op in one: return one[op] | R(a[0]) << 8
    if op in ('cmp/eq', 'tst', 'and', 'or') and a[0].startswith('#'):
        assert a[1].lower() == 'r0'
        v = imm(a[0], L)
        return {'cmp/eq': 0x8800, 'tst': 0xC800, 'and': 0xC900, 'or': 0xCB00}[op] | (s8(v) if op == 'cmp/eq' else v & 0xFF)
    two = {'add': 0x300C, 'sub': 0x3008, 'cmp/eq': 0x3000, 'cmp/hs': 0x3002, 'cmp/ge': 0x3003, 'cmp/hi': 0x3006,
           'cmp/gt': 0x3007, 'tst': 0x2008, 'and': 0x2009, 'or': 0x200B, 'extu.b': 0x600C, 'extu.w': 0x600D,
           'exts.b': 0x600E, 'exts.w': 0x600F, 'mov': 0x6003, 'mulu.w': 0x200E}
    if op == 'add' and a[0].startswith('#'): return 0x7000 | R(a[1]) << 8 | s8(imm(a[0], L))
    if op == 'mov' and a[0].startswith('#'): return 0xE000 | R(a[1]) << 8 | s8(imm(a[0], L))
    if op in two and re.fullmatch(r'r\d+', a[0].lower()) and re.fullmatch(r'r\d+', a[1].lower()):
        return two[op] | R(a[1]) << 8 | R(a[0]) << 4
    if op in ('mov.b', 'mov.w', 'mov.l'):
        sz = {'mov.b': 0, 'mov.w': 1, 'mov.l': 2}[op]; s, d = a[0].lower(), a[1].lower()
        if s.startswith('@') and s[1:2] not in ('r', '(', '-'):
            t = L[a[0][1:]]
            if sz == 2:
                d8 = (t - ((pc & ~3) + 4)); assert d8 % 4 == 0 and 0 <= d8 // 4 < 256, ins; return 0xD000 | R(d) << 8 | d8 // 4
            if sz == 1:
                d8 = t - pc - 4; assert d8 % 2 == 0 and 0 <= d8 // 2 < 256, ins; return 0x9000 | R(d) << 8 | d8 // 2
        m = re.fullmatch(r'@r(\d+)', s)
        if m and re.fullmatch(r'r\d+', d): return 0x6000 | R(d) << 8 | int(m.group(1)) << 4 | sz
        m = re.fullmatch(r'@r(\d+)\+', s)
        if m and re.fullmatch(r'r\d+', d): return 0x6004 | R(d) << 8 | int(m.group(1)) << 4 | sz
        m = re.fullmatch(r'@r(\d+)', d)
        if m and re.fullmatch(r'r\d+', s): return 0x2000 | int(m.group(1)) << 8 | R(s) << 4 | sz
        m = re.fullmatch(r'@-r(\d+)', d)
        if m and re.fullmatch(r'r\d+', s): return 0x2004 | int(m.group(1)) << 8 | R(s) << 4 | sz
        m = re.fullmatch(r'@\(r0,r(\d+)\)', s)
        if m: return 0x000C | R(d) << 8 | int(m.group(1)) << 4 | sz
        m = re.fullmatch(r'@\(r0,r(\d+)\)', d)
        if m: return 0x0004 | int(m.group(1)) << 8 | R(s) << 4 | sz
        m = re.fullmatch(r'@\((\w+),r(\d+)\)', s)
        if m and sz == 2: return 0x5000 | R(d) << 8 | int(m.group(2)) << 4 | int(m.group(1), 0) // 4
        if m and d == 'r0': return (0x8400 if sz == 0 else 0x8500) | int(m.group(2)) << 4 | int(m.group(1), 0) >> sz
        m = re.fullmatch(r'@\((\w+),r(\d+)\)', d)
        if m and sz == 2: return 0x1000 | int(m.group(2)) << 8 | R(s) << 4 | int(m.group(1), 0) // 4
        if m and s == 'r0': return (0x8000 if sz == 0 else 0x8100) | int(m.group(2)) << 4 | int(m.group(1), 0) >> sz
    raise ValueError('cannot encode: ' + ins)

def assemble(lines):
    for pass_ in (0, 1):
        L = labels if pass_ else {}
        out, pc = [], None
        for raw in lines:
            line, _, com = raw.partition(';'); line = line.strip()
            if not line:
                if com.strip() and pass_: out.append(f'; {com.strip()}')
                continue
            if line.endswith(':'):
                L[line[:-1]] = pc
                if pass_: out.append(f'; {line}')
                continue
            if line.startswith('.org'):
                pc = int(line.split()[1], 0); out.append(f'.org {pc:#010x}'); continue
            if line == '.align4':
                if pc % 4:
                    if pass_: out.append(f'0009  nop  ; align')
                    pc += 2
                continue
            if line.startswith('.long') or line.startswith('.word'):
                v = line.split()[1]; sz = 4 if line.startswith('.long') else 2
                if pass_: out.append(f'{line.split()[0]} {imm(v, L) if v in L or pass_ else 0:#x}' + (f'  ; {com.strip()}' if com.strip() else ''))
                pc += sz; continue
            if pass_:
                op = enc(line, pc, L); ins = next(md.disasm(op.to_bytes(2, 'big'), pc))
                out.append(f'{op:04x}  {ins.mnemonic} {ins.op_str}'.rstrip() + (f'  ; {com.strip()}' if com.strip() else ''))
            pc += 2
        if not pass_:
            labels = L
    return out, labels

if __name__ == '__main__':
    out, labels = assemble(open(sys.argv[1]).read().splitlines())
    with open(sys.argv[2], 'w') as f:
        f.write('\n'.join(out) + '\n')
    for k, v in labels.items(): print(f'{k} {v:#010x}')
