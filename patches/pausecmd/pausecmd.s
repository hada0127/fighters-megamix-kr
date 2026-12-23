; ; P3 PoC (plan 3.2 P3 5): the normal-mode pause shows 1P's move list (1P pause only).
; ; Source: tools/pausecmd/pausecmd.src -> tools/pausecmd/sh2enc.py -> this file, checked line by line by
; ; tools/asm/sh2asm.py (capstone); tools/pausecmd/mkwrites.py then writes writes.toml.
; ; Hooks (literal redirects only, see writes.toml):
; ;   0x060433E8: fight init's jsr @r0 at 0x0604336C (delay slot loads r4 = P1 char) -> load_hook
; ;   0x06042E24: pause frame's jsr @r1 at 0x06042DF2 (delay slot nop) -> pause_hook
; ;   0x06042E1C: pause frame's jsr @r1 at 0x06042DD6 (pause window close on unpause) -> close_hook
; ; Data (docs/qa/P3.md): move chunk = character table 0x06081CA8 + 28c + 14, loaded to LWRAM
; ; 0x00224000 by the game's own 0x0602EBB8 (as training does); name tiles/maps from the
; ; per-character record @(@(0x0608BED4 + 4c)); listed moves = flag bytes @(0x0608BFD4 + 8c).
; ; Scratch memory: LWRAM 0x00246000-0x00250C00 (dead during fights, P3 fill test).
; ; VDP2: name tiles to VRAM 0x17000 (char 0xB80, free in fights; saved and restored),
; ; NBG2 map rows 14-41 of planes A/B (pause box) edited in the game's map shadow 0x060B3000/
; ; 0x060B5000 (saved and restored), then copied to VRAM 0x40000/0x42000. Palette 5 of NBG2.
.org 0x060369a0
; load_hook:
4f22  sts.l pr,@-r15
2f46  mov.l r4,@-r15
d09a  mov.l 0x6036c10,r0
400b  jsr @r0  ; original fight asset load
0009  nop
64f6  mov.l @r15+,r4
d1ac  mov.l 0x6036c60,r1
2140  mov.b r4,@r1  ; whose list sits at 0x00224000
d098  mov.l 0x6036c14,r0
400b  jsr @r0  ; 0x0602EBB8(r4): load move chunk to 0x00224000 if the character has one
0009  nop
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; pause_hook:
d196  mov.l 0x6036c18,r1
6010  mov.b @r1,r0
8801  cmp/eq #1,r0
8b35  bf 0x6036a30  ; PoC: only a pause started by 1P
d195  mov.l 0x6036c1c,r1
6211  mov.w @r1,r2  ; 1P newly pressed buttons
d3a6  mov.l 0x6036c64,r3
6030  mov.b @r3,r0
2008  tst r0,r0
8926  bt 0x6036a1e
4f22  sts.l pr,@-r15  ; list open: it owns the pad
913b  mov.w 0x6036a4c,r1
2218  tst r1,r2
8b07  bf 0x60369e8
9139  mov.w 0x6036a4e,r1
2218  tst r1,r2
8b08  bf 0x60369f0
9137  mov.w 0x6036a50,r1
2218  tst r1,r2
8b0f  bf 0x6036a04
a018  bra 0x6036a18
0009  nop
; do_close:
b07d  bsr 0x6036ae6
0009  nop
a014  bra 0x6036a18
0009  nop
; do_up:
d39d  mov.l 0x6036c68,r3
6030  mov.b @r3,r0
2008  tst r0,r0
890f  bt 0x6036a18
70ff  add #-1,r0
2300  mov.b r0,@r3
b08b  bsr 0x6036b16
0009  nop
a00a  bra 0x6036a18
0009  nop
; do_down:
d399  mov.l 0x6036c6c,r3
6030  mov.b @r3,r0
2008  tst r0,r0
8905  bt 0x6036a18
d396  mov.l 0x6036c68,r3
6030  mov.b @r3,r0
7001  add #1,r0
2300  mov.b r0,@r3
b07f  bsr 0x6036b16
0009  nop
; done:
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; closed:
9115  mov.w 0x6036a4c,r1
2218  tst r1,r2
8905  bt 0x6036a30
4f22  sts.l pr,@-r15
b014  bsr 0x6036a52
0009  nop
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; orig:
d07b  mov.l 0x6036c20,r0
402b  jmp @r0  ; original pause menu handler, PR untouched
0009  nop
; close_hook:
d18b  mov.l 0x6036c64,r1
6010  mov.b @r1,r0
2008  tst r0,r0
8903  bt 0x6036a46
4f22  sts.l pr,@-r15
b051  bsr 0x6036ae6
0009  nop
4f26  lds.l @r15+,pr
; close_orig:
d077  mov.l 0x6036c24,r0
402b  jmp @r0  ; original 0x06042F8C, PR untouched
0009  nop
; W_trig:
.word 0x100  ; libretro A (Saturn B): toggle the list
; W_up:
.word 0x1000
; W_down:
.word 0x2000
; open:
4f22  sts.l pr,@-r15
d174  mov.l 0x6036c28,r1
6410  mov.b @r1,r4
644c  extu.b r4,r4
d181  mov.l 0x6036c60,r1
6010  mov.b @r1,r0
600c  extu.b r0,r0
3040  cmp/eq r4,r0
8b3d  bf 0x6036ae0  ; the loaded chunk is not this character's
6543  mov r4,r5
4508  shll2 r5
d170  mov.l 0x6036c2c,r1
315c  add r5,r1
6112  mov.l @r1,r1  ; per-character list object, 0 = no move list
2118  tst r1,r1
8936  bt 0x6036ae0
6112  mov.l @r1,r1  ; -> name record + 4
5611  mov.l @(4,r1),r6  ; name tile bytes
d06e  mov.l 0x6036c30,r0
3606  cmp/hi r0,r6
8931  bt 0x6036ae0  ; larger than the VRAM window (not needed for the PoC character)
5713  mov.l @(12,r1),r7  ; name tile source
71fc  add #-4,r1
6012  mov.l @r1,r0  ; name map base (entry -1, adjusted at boot by 0x0603D688)
92bf  mov.w 0x6036c04,r2
302c  add r2,r0
d27a  mov.l 0x6036c70,r2
2202  mov.l r0,@r2
6543  mov r4,r5
4508  shll2 r5
4500  shll r5
d168  mov.l 0x6036c34,r1
315c  add r5,r1
d268  mov.l 0x6036c38,r2
6020  mov.b @r2,r0
2008  tst r0,r0
8900  bt 0x6036a9e
7104  add #4,r1  ; same selector as training's 0x0603C21C
; use0:
6112  mov.l @r1,r1
d274  mov.l 0x6036c74,r2
2212  mov.l r1,@r2
2f66  mov.l r6,@-r15
2f76  mov.l r7,@-r15
d464  mov.l 0x6036c3c,r4  ; save VRAM window
d565  mov.l 0x6036c40,r5
d660  mov.l 0x6036c30,r6
b0a0  bsr 0x6036bf2
0009  nop
d464  mov.l 0x6036c44,r4  ; save pause box map rows, plane A
d564  mov.l 0x6036c48,r5
96a6  mov.w 0x6036c06,r6
b09b  bsr 0x6036bf2
0009  nop
d463  mov.l 0x6036c4c,r4  ; and plane B
d564  mov.l 0x6036c50,r5
96a1  mov.w 0x6036c06,r6
b096  bsr 0x6036bf2
0009  nop
64f6  mov.l @r15+,r4  ; upload name tiles
d55c  mov.l 0x6036c3c,r5
66f6  mov.l @r15+,r6
b091  bsr 0x6036bf2
0009  nop
d165  mov.l 0x6036c68,r1
e000  mov #0,r0
2100  mov.b r0,@r1
d163  mov.l 0x6036c64,r1
e001  mov #1,r0
2100  mov.b r0,@r1
b01b  bsr 0x6036b16
0009  nop
; open_ret:
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; close:
4f22  sts.l pr,@-r15
d457  mov.l 0x6036c48,r4
d556  mov.l 0x6036c44,r5
968b  mov.w 0x6036c06,r6
b080  bsr 0x6036bf2
0009  nop
d457  mov.l 0x6036c50,r4
d555  mov.l 0x6036c4c,r5
9686  mov.w 0x6036c06,r6
b07b  bsr 0x6036bf2
0009  nop
d450  mov.l 0x6036c40,r4
d54f  mov.l 0x6036c3c,r5
d64b  mov.l 0x6036c30,r6
b076  bsr 0x6036bf2
0009  nop
b066  bsr 0x6036bd6
0009  nop
d156  mov.l 0x6036c64,r1
e000  mov #0,r0
2100  mov.b r0,@r1
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; draw:
4f22  sts.l pr,@-r15
2f86  mov.l r8,@-r15
2f96  mov.l r9,@-r15
2fa6  mov.l r10,@-r15
2fb6  mov.l r11,@-r15
2fc6  mov.l r12,@-r15
d148  mov.l 0x6036c44,r1
e21c  mov #28,r2
; clrrow:
6313  mov r1,r3
7326  add #38,r3  ; plane A columns 19-63
e42d  mov #45,r4
e000  mov #0,r0
; clra:
2301  mov.w r0,@r3
4410  dt r4
8ffc  bf/s 0x6036b2e
7302  add #2,r3
9564  mov.w 0x6036c02,r5
6313  mov r1,r3
335c  add r5,r3
2301  mov.w r0,@r3  ; plane B columns 0-3 (screen 64-67)
7302  add #2,r3
2301  mov.w r0,@r3
7302  add #2,r3
2301  mov.w r0,@r3
7302  add #2,r3
2301  mov.w r0,@r3
955d  mov.w 0x6036c08,r5
315c  add r5,r1
4210  dt r2
8be9  bf 0x6036b26
d148  mov.l 0x6036c74,r1
6812  mov.l @r1,r8  ; listed-move flags (0xFF-terminated)
d146  mov.l 0x6036c70,r1
6912  mov.l @r1,r9  ; name map of move 0
d143  mov.l 0x6036c68,r1
6a10  mov.b @r1,r10
6aac  extu.b r10,r10
eb00  mov #0,r11
d142  mov.l 0x6036c6c,r1
e000  mov #0,r0
2100  mov.b r0,@r1
dc3a  mov.l 0x6036c54,r12
; nextk:
6084  mov.b @r8+,r0
88ff  cmp/eq #-1,r0
8916  bt 0x6036b9e
2008  tst r0,r0
890e  bt 0x6036b92  ; flag 0: not listed
2aa8  tst r10,r10
8902  bt 0x6036b7e
7aff  add #-1,r10
a00a  bra 0x6036b92
0009  nop
; drawit:
e008  mov #8,r0
3b00  cmp/eq r0,r11
8909  bt 0x6036b98
6493  mov r9,r4
65c3  mov r12,r5
b013  bsr 0x6036bb2
0009  nop
7b01  add #1,r11
903c  mov.w 0x6036c0a,r0
3c0c  add r0,r12
; skipname:
9037  mov.w 0x6036c04,r0
afe9  bra 0x6036b6a
390c  add r0,r9
; more_end:
d134  mov.l 0x6036c6c,r1
e001  mov #1,r0
2100  mov.b r0,@r1
; names_end:
b01a  bsr 0x6036bd6
0009  nop
6cf6  mov.l @r15+,r12
6bf6  mov.l @r15+,r11
6af6  mov.l @r15+,r10
69f6  mov.l @r15+,r9
68f6  mov.l @r15+,r8
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; putname:
e203  mov #3,r2
; pn_row:
e32c  mov #44,r3
6643  mov r4,r6
6753  mov r5,r7
; pn_col:
6065  mov.w @r6+,r0
9126  mov.w 0x6036c0c,r1
301c  add r1,r0
2701  mov.w r0,@r7
4310  dt r3
8ff9  bf/s 0x6036bba
7702  add #2,r7
7460  add #96,r4
911d  mov.w 0x6036c08,r1
351c  add r1,r5
4210  dt r2
8bf0  bf 0x6036bb4
000b  rts
0009  nop
; sync:
4f22  sts.l pr,@-r15
d41a  mov.l 0x6036c44,r4
d51f  mov.l 0x6036c58,r5
9613  mov.w 0x6036c06,r6
b008  bsr 0x6036bf2
0009  nop
d41a  mov.l 0x6036c4c,r4
d51d  mov.l 0x6036c5c,r5
960e  mov.w 0x6036c06,r6
b003  bsr 0x6036bf2
0009  nop
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; copy4:
6046  mov.l @r4+,r0
2502  mov.l r0,@r5
76fc  add #-4,r6
4615  cmp/pl r6
8dfa  bt/s 0x6036bf2
7504  add #4,r5
000b  rts
0009  nop
; W_planeB:
.word 0x2000  ; plane B shadow - plane A shadow
; W_120:
.word 0x120  ; one name map: 3 rows x 48 u16
; W_maprows:
.word 0xe00  ; 28 map rows x 128 bytes
; W_128:
.word 0x80
; W_384:
.word 0x180
; W_pnbase:
.word 0x5b80  ; palette 5, character 0xB80 (VRAM 0x17000)
0009  nop  ; align
; L_fightload:
.long 0x602e338
; L_movechunk:
.long 0x602ebb8
; L_pauser:
.long 0x60e1007
; L_newpad:
.long 0x6094914
; L_orig:
.long 0x6042e28
; L_closewin:
.long 0x6042f8c
; L_p1char:
.long 0x60e103c
; L_objtab:
.long 0x608bed4
; L_maxtiles:
.long 0x9000
; L_flagtab:
.long 0x608bfd4
; L_sel:
.long 0x609fb5c
; L_vtiles:
.long 0x25e17000
; L_bk_tiles:
.long 0x246000
; L_mapA:
.long 0x60b3700
; L_bk_mapA:
.long 0x24f000
; L_mapB:
.long 0x60b5700
; L_bk_mapB:
.long 0x24fe00
; L_row15:
.long 0x60b37a8
; L_vmapA:
.long 0x25e40700
; L_vmapB:
.long 0x25e42700
; L_loaded:
.long 0x6036c80
; L_open:
.long 0x6036c82
; L_top:
.long 0x6036c84
; L_more:
.long 0x6036c86
; L_vmaps:
.long 0x6036c78
; L_vflags:
.long 0x6036c7c
; v_maps:
.long 0x0
; v_flags:
.long 0x0
; v_loaded:
.word 0xff00  ; byte: character whose list was loaded, 0xFF = none
; v_open:
.word 0x0  ; byte: list shown
; v_top:
.word 0x0  ; byte: first listed ordinal on screen
; v_more:
.word 0x0  ; byte: more names below the last row
