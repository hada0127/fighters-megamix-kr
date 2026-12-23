; ; C1a (plan 3.3 C1, structure only): the normal pause shows the move list of the player who paused.
; ; Source: tools/pausecmd/pausecmd.src -> tools/pausecmd/sh2enc.py -> this file, checked line by line by
; ; tools/asm/sh2asm.py (capstone); tools/pausecmd/mkwrites.py then writes writes.toml.
; ; Hooks (literal redirects only, see writes.toml):
; ;   0x060433E8: fight init's jsr @r0 at 0x0604336C (r4 = P1 char, r6 = P2 char) -> load_hook
; ;   0x06042E24: pause frame's jsr @r1 at 0x06042DF2 (delay slot nop) -> pause_hook
; ;   0x06042E10: pause frame's jsr @r1 at 0x06042DA4 (pause toggle 0x06020144) -> start_gate
; ; Fight init runs again for every new fighter (team battle: docs/qa/C1a.md), so both lists always
; ; belong to the fighters on screen. Each list is the first SLOT bytes (33 sectors) of the character's
; ; move chunk (table 'chunks'), read by the game's chunk reader 0x0602DF54 into its slot:
; ;   P1 LWRAM 0x00224000, P2 0x00234800 (dead during fights, P3 fill test). Chunk pointers assume
; ;   0x00224000, so every pointer is moved by (slot - 0x00224000).
; ; Game data (22 characters): object 0x0608BED4[c] -> name descriptor; flags 0x0608BFD4[2c+sel].
; ; External data (object 0): the chunk starts with u32 flags, maps, tiles (same meaning and base).
; ; Chunk -1 = no data yet: the list opens empty.
; ; Drawing: 8 names x 3 rows x 48 cells in columns 20-63 of plane A and 0-3 of plane B, map rows
; ; 15-38 of the game's NBG2 shadow 0x060B3000 / 0x060B5000 (rows 14-41 saved, restored at close),
; ; copied to VRAM. Every visible cell gets its own VDP2 character, copied from the pool, so pool
; ; size does not matter. Those characters (VRAM 0x17000-0x1FFFF, 0xB80-0xFFF) belong to the stage
; ; on some stages: while the list is open only NBG2 is shown (BGON buffer 0x060FFCE0), each
; ; 144-character row is saved before its first use and put back one row per frame after closing.
; ; START closes the list like A (start_gate keeps the pause), so the fight never resumes early.
; ; Frame time: a page change only clears the box; then one name per paused frame, so no paused frame
; ; overruns (a lost main-loop pass shifts the game's per-frame random number, docs/qa/C1a.md).
; ; Scratch: LWRAM 0x00245000 maps (0x1C00), 0x00246C00 characters (0x9000). Palette 5 of NBG2.
.org 0x060369a0
; load_hook:
4f22  sts.l pr,@-r15
2f66  mov.l r6,@-r15
2f46  mov.l r4,@-r15
d030  mov.l 0x6036a68,r0
400b  jsr @r0  ; original fight asset load
0009  nop
d538  mov.l 0x6036a90,r5
e000  mov #0,r0
1501  mov.l r0,@(4,r5)  ; open, top, count, row
1502  mov.l r0,@(8,r5)  ; saved rows, stage layers to restore
64f6  mov.l @r15+,r4
750c  add #12,r5  ; record 0 = P1
d62e  mov.l 0x6036a74,r6
b009  bsr 0x60369d0
0009  nop
64f6  mov.l @r15+,r4
d533  mov.l 0x6036a90,r5
751c  add #28,r5  ; record 1 = P2
d62c  mov.l 0x6036a78,r6
b003  bsr 0x60369d0
0009  nop
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; loadlist:
4f22  sts.l pr,@-r15
644c  extu.b r4,r4
2542  mov.l r4,@r5
d02d  mov.l 0x6036a8c,r0
1501  mov.l r0,@(4,r5)  ; empty list until data is read
6043  mov r4,r0
300c  add r0,r0
d12a  mov.l 0x6036a88,r1
071d  mov.w @(r0,r1),r7  ; list chunk, -1 = none
4711  cmp/pz r7
8b3c  bf 0x6036a60
2f46  mov.l r4,@-r15
2f56  mov.l r5,@-r15
2f66  mov.l r6,@-r15
6173  mov r7,r1
4108  shll2 r1
d21f  mov.l 0x6036a70,r2
312c  add r2,r1  ; chunk table entry {u16 sectors, u16 start}
6211  mov.w @r1,r2
2f16  mov.l r1,@-r15
2f26  mov.l r2,@-r15
e021  mov #33,r0
2101  mov.w r0,@r1  ; read only SLOT = 33 sectors
6473  mov r7,r4
6563  mov r6,r5
d01a  mov.l 0x6036a6c,r0
400b  jsr @r0  ; 0x0602DF54(chunk, destination)
0009  nop
62f6  mov.l @r15+,r2
61f6  mov.l @r15+,r1
2121  mov.w r2,@r1  ; restore the sector count
66f6  mov.l @r15+,r6
65f6  mov.l @r15+,r5
64f6  mov.l @r15+,r4
d717  mov.l 0x6036a74,r7
6363  mov r6,r3
3378  sub r7,r3  ; pointer shift = slot - 0x00224000
6043  mov r4,r0
4008  shll2 r0
d117  mov.l 0x6036a7c,r1
011e  mov.l @(r0,r1),r1  ; game list object, 0 = external data
2118  tst r1,r1
8913  bt 0x6036a4e
6112  mov.l @r1,r1  ; -> name descriptor + 4
5213  mov.l @(12,r1),r2  ; name tiles
71fc  add #-4,r1
6712  mov.l @r1,r7  ; name maps - 0x120 (boot adjust 0x0603D688)
e012  mov #18,r0
4008  shll2 r0
4008  shll2 r0
370c  add r0,r7
6043  mov r4,r0
4008  shll2 r0
4000  shll r0
d110  mov.l 0x6036a80,r1
310c  add r0,r1
d010  mov.l 0x6036a84,r0
6000  mov.b @r0,r0
2008  tst r0,r0
8900  bt 0x6036a4a
7104  add #4,r1  ; same flag-array choice as training's 0x0603C21C
; ll_f0:
a003  bra 0x6036a54
6112  mov.l @r1,r1
; ll_ext:
6162  mov.l @r6,r1
5761  mov.l @(4,r6),r7
5262  mov.l @(8,r6),r2
; ll_set:
313c  add r3,r1
373c  add r3,r7
323c  add r3,r2
1511  mov.l r1,@(4,r5)
1572  mov.l r7,@(8,r5)
1523  mov.l r2,@(12,r5)
; ll_ret:
4f26  lds.l @r15+,pr
000b  rts
0009  nop
0009  nop  ; align
; L_fightload:
.long 0x602e338
; L_readchunk:
.long 0x602df54
; L_chunktab:
.long 0x6081670
; L_load:
.long 0x224000  ; P1 slot = the address the chunk pointers assume
; L_slot1:
.long 0x234800  ; P2 slot = P1 slot + 33 sectors
; L_objtab:
.long 0x608bed4
; L_flagtab:
.long 0x608bfd4
; L_sel:
.long 0x609fb5c
; L_chunks:
.long 0x6036e1e
; L_empty:
.long 0x6036e1c
; L_vars0:
.long 0x6036df0
; pause_hook:
d136  mov.l 0x6036b70,r1
6010  mov.b @r1,r0
8805  cmp/eq #5,r0
8957  bt 0x6036b4c  ; training keeps its own list
d135  mov.l 0x6036b74,r1
6010  mov.b @r1,r0
600c  extu.b r0,r0
70ff  add #-1,r0  ; 0 = 1P paused, 1 = 2P
e101  mov #1,r1
3016  cmp/hi r1,r0
8950  bt 0x6036b4c
6503  mov r0,r5
d132  mov.l 0x6036b78,r1
2008  tst r0,r0
8900  bt 0x6036ab4
7118  add #24,r1  ; 2P pad 0x0609492C
; pad1:
6211  mov.w @r1,r2  ; newly pressed buttons of the pausing player
d333  mov.l 0x6036b84,r3
8434  mov.b @(4,r3),r0
2008  tst r0,r0
8934  bt 0x6036b28
4f22  sts.l pr,@-r15  ; list open: it owns the pad
9154  mov.w 0x6036b6c,r1
2218  tst r1,r2
8b2b  bf 0x6036b1e  ; A or START closes the list (start_gate keeps the game paused)
e400  mov #0,r4  ; scroll step
9151  mov.w 0x6036b6e,r1
2218  tst r1,r2
8900  bt 0x6036ad0
74ff  add #-1,r4
; s_down:
4100  shll r1
2218  tst r1,r2
8900  bt 0x6036ad8
7401  add #1,r4
; s_left:
4100  shll r1
2218  tst r1,r2
8900  bt 0x6036ae0
74f8  add #-8,r4
; s_right:
4100  shll r1
2218  tst r1,r2
8900  bt 0x6036ae8
7408  add #8,r4
; s_sum:
8435  mov.b @(5,r3),r0
660c  extu.b r0,r6  ; old top
346c  add r6,r4
8436  mov.b @(6,r3),r0
600c  extu.b r0,r0
70f8  add #-8,r0  ; last top = listed - 8
3407  cmp/gt r0,r4
8b00  bf 0x6036afa
6403  mov r0,r4
; s_low:
4411  cmp/pz r4
8900  bt 0x6036b00
e400  mov #0,r4
; s_same:
3460  cmp/eq r6,r4
8905  bt 0x6036b10
6043  mov r4,r0
8035  mov.b r0,@(5,r3)
b082  bsr 0x6036c10  ; new page: this frame clears, the next 8 frames draw one name each
0009  nop
a009  bra 0x6036b22
0009  nop
; s_row:
8437  mov.b @(7,r3),r0
8808  cmp/eq #8,r0
8905  bt 0x6036b22
b09d  bsr 0x6036c54
0009  nop
a002  bra 0x6036b22
0009  nop
; do_close:
b063  bsr 0x6036be8
0009  nop
; done:
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; closed:
8535  mov.w @(10,r3),r0
2008  tst r0,r0
8b08  bf 0x6036b40  ; list just closed: put the stage graphics back first
911c  mov.w 0x6036b6a,r1
2218  tst r1,r2
890b  bt 0x6036b4c
4f22  sts.l pr,@-r15
b027  bsr 0x6036b88
0009  nop
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; restoring:
4f22  sts.l pr,@-r15
b0d4  bsr 0x6036cee
0009  nop
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; orig:
d00b  mov.l 0x6036b7c,r0
402b  jmp @r0  ; original pause menu handler, PR untouched
0009  nop
; start_gate:
d10c  mov.l 0x6036b84,r1  ; open or the stage graphics are being put back, START does not unpause
8414  mov.b @(4,r1),r0  ; (it closes the list instead, see pause_hook), so the game never resumes
6203  mov r0,r2  ; with the list's VRAM still borrowed
8515  mov.w @(10,r1),r0
202b  or r2,r0
2008  tst r0,r0
8b02  bf 0x6036b66
d007  mov.l 0x6036b80,r0
402b  jmp @r0  ; original toggle, PR untouched
0009  nop
; gate_shut:
000b  rts
0009  nop
; W_trig:
.word 0x100  ; libretro A (Saturn B): open the list
; W_shut:
.word 0x900  ; A or START: close it
; W_up:
.word 0x1000  ; then down 0x2000, left 0x4000, right 0x8000
; L_mode:
.long 0x60e1002  ; 1 arcade, 2 survival, 3 VS, 4 team, 5 training
; L_pauser:
.long 0x60e1007
; L_newpad:
.long 0x6094914
; L_orig:
.long 0x6042e28
; L_toggle:
.long 0x6020144
; L_vars1:
.long 0x6036df0
; open:
4f22  sts.l pr,@-r15
6153  mov r5,r1
4108  shll2 r1
4108  shll2 r1
710c  add #12,r1
313c  add r3,r1  ; that player's record
d28c  mov.l 0x6036dc8,r2
325c  add r5,r2
6020  mov.b @r2,r0  ; fighter on screen now
600c  extu.b r0,r0
6212  mov.l @r1,r2
3200  cmp/eq r0,r2
8b1f  bf 0x6036be2  ; record is for another fighter: stay in the menu
2312  mov.l r1,@r3
5111  mov.l @(4,r1),r1  ; flags
e200  mov #0,r2
; cnt_loop:
6014  mov.b @r1+,r0
88ff  cmp/eq #-1,r0
8903  bt 0x6036bb6
2008  tst r0,r0
89fa  bt 0x6036ba8
aff9  bra 0x6036ba8
7201  add #1,r2
; cnt_end:
6023  mov r2,r0
8036  mov.b r0,@(6,r3)  ; listed moves
e000  mov #0,r0
8035  mov.b r0,@(5,r3)  ; top
e001  mov #1,r0
8034  mov.b r0,@(4,r3)  ; open
d187  mov.l 0x6036de0,r1
6011  mov.w @r1,r0
8135  mov.w r0,@(10,r3)  ; stage layers to restore at close
c904  and #4,r0
2101  mov.w r0,@r1  ; NBG2 only: the list may borrow stage characters
d480  mov.l 0x6036dd0,r4  ; save pause box map rows of both planes
d582  mov.l 0x6036dd8,r5
96f4  mov.w 0x6036dbc,r6
b0e8  bsr 0x6036da6
0009  nop
d47f  mov.l 0x6036dd4,r4
96f0  mov.w 0x6036dbc,r6
b0e4  bsr 0x6036da6
0009  nop
b017  bsr 0x6036c10
0009  nop
; open_ret:
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; close:
4f22  sts.l pr,@-r15
d47b  mov.l 0x6036dd8,r4
d578  mov.l 0x6036dd0,r5
96e5  mov.w 0x6036dbc,r6
b0d9  bsr 0x6036da6
0009  nop
d577  mov.l 0x6036dd4,r5
96e1  mov.w 0x6036dbc,r6
b0d5  bsr 0x6036da6
0009  nop
d474  mov.l 0x6036dd0,r4
96dd  mov.w 0x6036dbc,r6
b0b7  bsr 0x6036d72
0009  nop
d179  mov.l 0x6036dec,r1
e000  mov #0,r0
8014  mov.b r0,@(4,r1)
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; clear:
4f22  sts.l pr,@-r15
d16f  mov.l 0x6036dd0,r1
e21c  mov #28,r2
; clrrow:
6313  mov r1,r3
7326  add #38,r3  ; plane A columns 19-63
e42d  mov #45,r4
e000  mov #0,r0
; clra:
2301  mov.w r0,@r3
4410  dt r4
8ffc  bf/s 0x6036c1e
7302  add #2,r3
95cb  mov.w 0x6036dc0,r5
6313  mov r1,r3
335c  add r5,r3
2301  mov.w r0,@r3  ; plane B columns 0-3 (screen 64-67)
7302  add #2,r3
2301  mov.w r0,@r3
7302  add #2,r3
2301  mov.w r0,@r3
7302  add #2,r3
2301  mov.w r0,@r3
95c0  mov.w 0x6036dbe,r5
315c  add r5,r1
4210  dt r2
8be9  bf 0x6036c16
d16a  mov.l 0x6036dec,r1
8017  mov.b r0,@(7,r1)  ; next name row = 0
d462  mov.l 0x6036dd0,r4
96b8  mov.w 0x6036dbc,r6
b092  bsr 0x6036d72
0009  nop
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; drawrow:
4f22  sts.l pr,@-r15
2f86  mov.l r8,@-r15
2f96  mov.l r9,@-r15
2fa6  mov.l r10,@-r15
2fb6  mov.l r11,@-r15
2fc6  mov.l r12,@-r15
2fd6  mov.l r13,@-r15
d162  mov.l 0x6036dec,r1
8417  mov.b @(7,r1),r0
6b0c  extu.b r0,r11  ; row
7001  add #1,r0
8017  mov.b r0,@(7,r1)
8415  mov.b @(5,r1),r0
6a0c  extu.b r0,r10
3abc  add r11,r10  ; listed moves to skip = top + row
6212  mov.l @r1,r2  ; record
5821  mov.l @(4,r2),r8  ; flags (0xFF-terminated)
5922  mov.l @(8,r2),r9  ; name map of move 0
5d23  mov.l @(12,r2),r13  ; tile pool
60b3  mov r11,r0
300c  add r0,r0
30bc  add r11,r0
4018  shll8 r0
4001  shlr r0  ; row x 0x180 (3 map rows)
dc55  mov.l 0x6036ddc,r12
3c0c  add r0,r12
4008  shll2 r0
6103  mov r0,r1
4000  shll r0
301c  add r1,r0  ; row x 0x1200 (144 characters)
d54e  mov.l 0x6036dcc,r5
350c  add r0,r5
; nextk:
6084  mov.b @r8+,r0
88ff  cmp/eq #-1,r0
8920  bt 0x6036cdc
2008  tst r0,r0
891b  bt 0x6036cd6  ; flag 0: not listed
2aa8  tst r10,r10
8901  bt 0x6036ca6
a018  bra 0x6036cd6
7aff  add #-1,r10
; drawit:
d151  mov.l 0x6036dec,r1
8418  mov.b @(8,r1),r0
30b0  cmp/eq r11,r0
8b09  bf 0x6036cc2  ; slice already saved this time
7001  add #1,r0
8018  mov.b r0,@(8,r1)
2f56  mov.l r5,@-r15
6453  mov r5,r4
d54b  mov.l 0x6036de4,r5
354c  add r4,r5  ; save this row's 144 characters
9684  mov.w 0x6036dc6,r6
b06b  bsr 0x6036d96
0009  nop
65f6  mov.l @r15+,r5
; dr_put:
b033  bsr 0x6036d2c
0009  nop
9078  mov.w 0x6036dba,r0
64c3  mov r12,r4
3408  sub r0,r4  ; start of the name's first map row
9674  mov.w 0x6036db8,r6
b050  bsr 0x6036d72
0009  nop
a003  bra 0x6036cdc
0009  nop
; skipname:
906e  mov.w 0x6036db6,r0
afdc  bra 0x6036c94
390c  add r0,r9
; row_end:
6df6  mov.l @r15+,r13
6cf6  mov.l @r15+,r12
6bf6  mov.l @r15+,r11
6af6  mov.l @r15+,r10
69f6  mov.l @r15+,r9
68f6  mov.l @r15+,r8
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; restore_step:
4f22  sts.l pr,@-r15
d33e  mov.l 0x6036dec,r3
8438  mov.b @(8,r3),r0
600c  extu.b r0,r0
2008  tst r0,r0
8910  bt 0x6036d1c
70ff  add #-1,r0
8038  mov.b r0,@(8,r3)
6103  mov r0,r1
4108  shll2 r1
4100  shll r1
310c  add r0,r1
4118  shll8 r1
4100  shll r1  ; slice x 0x1200
d530  mov.l 0x6036dcc,r5
351c  add r1,r5
d435  mov.l 0x6036de4,r4
345c  add r5,r4
9658  mov.w 0x6036dc6,r6
b03f  bsr 0x6036d96
0009  nop
a005  bra 0x6036d26
0009  nop
; rs_layers:
8535  mov.w @(10,r3),r0
d130  mov.l 0x6036de0,r1
2101  mov.w r0,@r1
e000  mov #0,r0
8135  mov.w r0,@(10,r3)
; rs_ret:
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; putname:
4f22  sts.l pr,@-r15
6193  mov r9,r1
e203  mov #3,r2
; pn_row:
67c3  mov r12,r7
e330  mov #48,r3
; pn_col:
e004  mov #4,r0
3300  cmp/eq r0,r3
8b01  bf 0x6036d40
9041  mov.w 0x6036dc2,r0
370c  add r0,r7  ; column 64 = plane B column 0
; pn_cell:
6053  mov r5,r0
4009  shlr2 r0
4009  shlr2 r0
4001  shlr r0  ; low 16 bits = VDP2 character of this cell
943c  mov.w 0x6036dc4,r4
204b  or r4,r0
2701  mov.w r0,@r7
7702  add #2,r7
6415  mov.w @r1+,r4
4408  shll2 r4
4408  shll2 r4
4400  shll r4
34dc  add r13,r4
e620  mov #32,r6
b023  bsr 0x6036da6  ; pool tile -> this cell's character
0009  nop
4310  dt r3
8be8  bf 0x6036d36
902b  mov.w 0x6036dbe,r0
3c0c  add r0,r12
4210  dt r2
8be2  bf 0x6036d32
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; syncrows:
4f22  sts.l pr,@-r15
2f46  mov.l r4,@-r15
2f66  mov.l r6,@-r15
d51b  mov.l 0x6036de8,r5
354c  add r4,r5
b013  bsr 0x6036da6
0009  nop
66f6  mov.l @r15+,r6
64f6  mov.l @r15+,r4
901c  mov.w 0x6036dc0,r0
340c  add r0,r4
d517  mov.l 0x6036de8,r5
354c  add r4,r5
b00b  bsr 0x6036da6
0009  nop
4f26  lds.l @r15+,pr
000b  rts
0009  nop
; copy4:
6046  mov.l @r4+,r0
2502  mov.l r0,@r5
76fc  add #-4,r6
4615  cmp/pl r6
8dfa  bt/s 0x6036d96
7504  add #4,r5
000b  rts
0009  nop
; copy2:
6045  mov.w @r4+,r0
2501  mov.w r0,@r5
76fe  add #-2,r6
4615  cmp/pl r6
8dfa  bt/s 0x6036da6
7502  add #2,r5
000b  rts
0009  nop
; W_120:
.word 0x120  ; one name map: 3 rows x 48 u16
; W_384:
.word 0x180  ; 3 map rows
; W_rowsync:
.word 0x1a8  ; 3 map rows + 20 columns back to column 0
; W_maprows:
.word 0xe00  ; 28 map rows x 128 bytes
; W_128:
.word 0x80
; W_planeB:
.word 0x2000  ; plane B shadow - plane A shadow
; W_wrap:
.word 0x1f80  ; plane A column 64 -> plane B column 0
; W_pal:
.word 0x5000  ; palette 5
; W_slice:
.word 0x1200  ; one name row: 144 characters
; L_chars:
.long 0x60e103c  ; P1 char, then P2 char
; L_vtiles:
.long 0x25e17000
; L_mapA:
.long 0x60b3700  ; NBG2 shadow plane A row 14
; L_mapB:
.long 0x60b5700
; L_bk_maps:
.long 0x245000  ; plane A rows, then plane B rows (0x1C00)
; L_row15:
.long 0x60b37a8  ; row 15, column 20
; L_bgon:
.long 0x60ffce0  ; BGON in the game's VDP2 register buffer (copied to VDP2 every frame)
; L_bkdelta:
.long 0xda42fc00  ; backup 0x00246C00 - VRAM 0x25E17000
; L_vdelta:
.long 0x1fd8d000  ; VRAM 0x25E40000 - shadow 0x060B3000 (same for plane B)
; L_vars:
.long 0x6036df0
; vars:
.long 0x0  ; record of the open list
.word 0x0  ; byte open, byte top
.word 0x8  ; byte listed count, byte next name row (8 = page done)
.word 0x0  ; byte character rows saved, pad
.word 0x0  ; BGON to restore, 0 = none
.long 0xffffffff  ; record 0 (P1): char, flags, maps, tiles
.long 0x0
.long 0x0
.long 0x0
.long 0xffffffff  ; record 1 (P2)
.long 0x0
.long 0x0
.long 0x0
; empty:
.word 0xffff  ; empty flag list
; chunks:
.word 0x9  ; 0 GRACE
.word 0x13  ; 1 BAHN
.word 0x1d  ; 2 RAXEL
.word 0x27  ; 3 TOKIO
.word 0x31  ; 4 SANMAN
.word 0x3b  ; 5 JANE
.word 0x47  ; 6 CANDY
.word 0x51  ; 7 PICKY
.word 0x59  ; 8 MAHLER
.word 0xffff  ; 9 DEKU (external)
.word 0x6c  ; 10 KUMACHAN
.word 0xffff  ; 11 BEAN (external)
.word 0xffff  ; 12 BARK (external)
.word 0xffff  ; 13 URABAHN (external)
.word 0xffff  ; 14 HORNET (external)
.word 0x92  ; 15 B.M.
.word 0x9a  ; 16 AKIRA
.word 0xa2  ; 17 PAI
.word 0xaa  ; 18 LAU
.word 0xb2  ; 19 WOLF
.word 0xba  ; 20 JEFFRY
.word 0xc2  ; 21 KAGE
.word 0xca  ; 22 SARAH
.word 0xd2  ; 23 JACKY
.word 0xda  ; 24 SHUN
.word 0xe2  ; 25 LION
.word 0xea  ; 26 DURAL
.word 0xffff  ; 27 KIDS AKIRA (external)
.word 0xffff  ; 28 KIDS SARAH (external)
.word 0xffff  ; 29 SIBA (external)
.word 0xffff  ; 30 RENTAHERO (external)
.word 0xffff  ; 31 JANET (external)
