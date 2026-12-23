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
out='''# Expected Writes of the pausecmd component (plan P3 5 PoC: move list from the normal pause).
# Code: patches/pausecmd/pausecmd.s, assembled and capstone-checked by tools/asm/sh2asm.py.
# SH-2 address = 0x06004000 + offset. Only the 'pausecmd' cave (0x060369A0, 3048 B) is used.
# Debug scene records 50/51 are redirected by patches/unlock (not registered again here).

'''
assert org==0x060369a0 and len(code)<=3048
out+=w(org-B, code, f'# Cave code + data, {len(code)} of 3048 bytes.')
out+='\n'+lit(0x060433E8,0x0602E338,lab['load_hook'],"# Fight init (0x06043344-0x06043370): literal of jsr @r0 at 0x0604336C, delay slot\n# mov.b @r10,r4 (P1 character). load_hook calls the original 0x0602E338, then the game's\n# own move-chunk loader 0x0602EBB8 for that character (training init order 0x0603C5E4-0x0603C600).")
out+='\n'+lit(0x06042E24,0x06042E28,lab['pause_hook'],'# Paused frame: literal of jsr @r1 at 0x06042DF2 (delay slot nop) that runs the pause menu\n# handler 0x06042E28. pause_hook takes the pad while the list is open, else jumps to the original.')
out+='\n'+lit(0x06042E1C,0x06042F8C,lab['close_hook'],'# Unpause: literal of jsr @r1 at 0x06042DD6 that closes the pause window (0x06042F8C).\n# close_hook restores the saved VRAM/map first when the list is still open.')
open('patches/pausecmd/writes.toml','w').write(out)
