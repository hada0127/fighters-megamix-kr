#!/usr/bin/env python3
"""Write patches/pausecmd/writes.toml from the sh2asm segment and sh2enc labels.
usage (from the checkout root): mkwrites.py EXE SEGMENT_HEX LABELS"""
import hashlib, struct, sys
x=open(sys.argv[1],'rb').read()
B=0x06004000
seg=open(sys.argv[2]).read().split()
code=bytes.fromhex(seg[1]); org=int(seg[0],16)
lab={}
for l in open(sys.argv[3]):
    k,v=l.split(); lab[k]=int(v,16)
def w(off, data, comment):
    exp=hashlib.sha256(x[off:off+len(data)]).hexdigest()
    return f'{comment}\n[[write]]\nwriter = "pausecmd"\nfile = "1ST_READ.DAT"\noffset = {off:#x}\nexpect_sha256 = "{exp}"  # {x[off:off+min(4,len(data))].hex()}{"..." if len(data)>4 else ""}\ndata = "{data.hex()}"\n'
def lit(addr, old, new, comment):
    off=addr-B
    assert struct.unpack('>I',x[off:off+4])[0]==old, hex(addr)
    return w(off, struct.pack('>I',new), comment)
# The cave's chunk table must agree with the game's own tables: a game list keeps its chunk, a
# character without a game list (object 0) may only hold -1 or a build-supplied external chunk.
CHARS, OBJS = 0x06081CA8, 0x0608BED4
for c in range(32):
    tbl = struct.unpack_from('>H', code, lab['chunks'] - org + 2 * c)[0]
    game = struct.unpack_from('>H', x, CHARS + 28 * c + 14 - B)[0]
    if struct.unpack_from('>I', x, OBJS + 4 * c - B)[0]:
        assert tbl == game, f'char {c}: chunks table {tbl} != game chunk {game}'
    else:
        assert game == 0xFFFF, f'char {c}: no game list object but game chunk {game}'
out='''# Expected Writes of the pausecmd component (plan C1a: move list of the pausing player).
# Code: patches/pausecmd/pausecmd.s, assembled and capstone-checked by tools/asm/sh2asm.py.
# SH-2 address = 0x06004000 + offset. Only the 'pausecmd' cave (0x060369A0, 3048 B) is used.
# Debug scene records 50/51 are redirected by patches/unlock (not registered again here).

'''
assert org==0x060369a0 and len(code)<=3048
out+=w(org-B, code, f'# Cave code + data, {len(code)} of 3048 bytes.')
out+='\n'+lit(0x060433E8,0x0602E338,lab['load_hook'],"# Fight init (0x06043344-0x06043370): literal of jsr @r0 at 0x0604336C, delay slot\n# mov.b @r10,r4 (r4 = P1 character, r6 = P2 character). load_hook calls the original 0x0602E338,\n# then reads the first 33 sectors of both characters' move chunks with the game's 0x0602DF54.")
out+='\n'+lit(0x06042E24,0x06042E28,lab['pause_hook'],'# Paused frame: literal of jsr @r1 at 0x06042DF2 (delay slot nop) that runs the pause menu\n# handler 0x06042E28. pause_hook takes the pad while the list is open, else jumps to the original.')
out+='\n'+lit(0x06042E10,0x06020144,lab['start_gate'],'# Pause toggle: literal of jsr @r1 at 0x06042DA4 (delay slot mov.l @(4,r8),r4), its only load.\n# start_gate skips the toggle while the list is open or its VRAM is being put back, so START\n# never resumes the fight with borrowed stage characters; it closes the list instead.')
open('patches/pausecmd/writes.toml','w').write(out)
