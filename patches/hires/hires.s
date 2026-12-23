; hires component (task P1, plan requirement 2): fight scenes render VDP1 at 352x448.
; Annotated hex for tools/asm/sh2asm.py; writes.toml carries the same bytes (tests/test_hires.py).
;
; 0x06042FC4 is the game's fight-scene video setup, reached from six scene starts
; (0x602AE18 0x603AB94 0x603C644 0x6041D28 0x6043416 0x6045306):
;   jsr 0x0605D664 with r4 = SGL TV mode   (mode-set body: TVMR, FBCR.DIE, system/user clip, local coords)
;   SGL frame count = 1, 0x060FFC68 = 0x02A94A51
;   jsr 0x060221A0 with r4 = projection mode (r4=1: Ry of the 1/Z table 0x0607AC28 entries 6..1918
;                                             doubled, r4=0: halved back; flag 0x0607AC24)
; The game already has the 352x448 variant of this routine at 0x06042FF8 (mode 20 + r4=1); this patch
; makes the fight routine use the same two arguments. Fight exit 0x06042C8C calls 0x060221A0(0), so
; the table returns to normal for other scenes. TV mode 20 = SGL TV_352x448: FBCR.DIE=1, clip Y 447,
; local Y 224; the SGL VBlank handler (0x0606085A) then writes FBCR = DIE | TVSTAT.ODD<<2 every field.
; VDP2 TVMD is not touched by 0x0605D664 (stays 0x81C3).
; Hook rules for these two: both are jsr delay slots (no branch or PC-relative op allowed there; an
; immediate move is fine); no literal, no PR change.

.org 0x06042FCA          ; delay slot of jsr @r1 (r1 = 0x0605D664), was e404 mov #4,r4
e414  mov #20,r4
.org 0x06042FDC          ; delay slot of jsr @r0 (r0 = 0x060221A0), was e400 mov #0,r4
e401  mov #1,r4


; Guard band of the polygon emitters (plan G2 fallback (a): an element whose Y path differs).
; Eight emitters drop a polygon/sprite when any projected vertex lies outside +-b, one bound for x and
; y (b = 0xE0 for 4-vertex polygons, 0x100 for points/sprites; the only such checks in 1ST_READ.DAT).
; The bound was about twice the 224-line half height; with y doubled, +-0xE0 became exactly the
; screen edge and stage polygons crossing the top or bottom edge vanished (rooftop replay fence).
; Each inline check is replaced by a call to a cave routine that keeps x at +-b and tests y at +-2b,
; so x culling stays as in the original. Every hooked function saves PR in its prologue (address in
; the site comment), so jsr is safe; r0 is free at every site (the old check loaded it first); the
; routines clobber only the registers the old inline checks clobbered. The rest of each old block
; after the new code is unreachable. Cave: hires range 0x060367A0-0x0603699F (data/codecave.toml).

.org 0x060367a0         ; chk4 (emitters with 4-vertex polygons): in r1 = bound b, r5..r8 = vertex
;                           pointers; T=1 when every |x| < b and every |y| < 2b. Clobbers r0 r1 r2.
621b  neg r1,r2                   ; r2 = -b
8550  mov.w @(0,r5),r0            ; x of vertex 0
3107  cmp/gt r0,r1
8b25  bf 0x60367f4
3027  cmp/gt r2,r0
8b23  bf 0x60367f4
8560  mov.w @(0,r6),r0            ; x of vertex 1
3107  cmp/gt r0,r1
8b20  bf 0x60367f4
3027  cmp/gt r2,r0
8b1e  bf 0x60367f4
8570  mov.w @(0,r7),r0            ; x of vertex 2
3107  cmp/gt r0,r1
8b1b  bf 0x60367f4
3027  cmp/gt r2,r0
8b19  bf 0x60367f4
8580  mov.w @(0,r8),r0            ; x of vertex 3
3107  cmp/gt r0,r1
8b16  bf 0x60367f4
3027  cmp/gt r2,r0
8b14  bf 0x60367f4
4100  shll r1                     ; bound for y = 2b
4200  shll r2
8551  mov.w @(2,r5),r0            ; y of vertex 0
3107  cmp/gt r0,r1
8b0f  bf 0x60367f4
3027  cmp/gt r2,r0
8b0d  bf 0x60367f4
8561  mov.w @(2,r6),r0            ; y of vertex 1
3107  cmp/gt r0,r1
8b0a  bf 0x60367f4
3027  cmp/gt r2,r0
8b08  bf 0x60367f4
8571  mov.w @(2,r7),r0            ; y of vertex 2
3107  cmp/gt r0,r1
8b05  bf 0x60367f4
3027  cmp/gt r2,r0
8b03  bf 0x60367f4
8581  mov.w @(2,r8),r0            ; y of vertex 3
3107  cmp/gt r0,r1
8b00  bf 0x60367f4
3027  cmp/gt r2,r0
000b  rts
0009  nop
; chk1 (0x060367f8, point emitters): in r1 = b, r9 -> projected point; T=1 when |x| < b and
;   |y| < 2b. Clobbers r0 r1 r2.
621b  neg r1,r2                   ; r2 = -b
8590  mov.w @(0,r9),r0            ; x
3107  cmp/gt r0,r1
8b07  bf 0x6036810
3027  cmp/gt r2,r0
8b05  bf 0x6036810
4100  shll r1                     ; bound for y = 2b
4200  shll r2
8591  mov.w @(2,r9),r0            ; y
3107  cmp/gt r0,r1
8b00  bf 0x6036810
3027  cmp/gt r2,r0
000b  rts
0009  nop
; chkr (0x06036814, sprite emitters): in r3 = x, r10 = y; T=1 when |x| < 0x100 and |y| < 0x200.
;   Clobbers r0 r12 (as the original inline check did).
e001  mov #1,r0                   ; r0 = 0x100 (the original literal)
4018  shll8 r0
6c0b  neg r0,r12                  ; r12 = -0x100
3037  cmp/gt r3,r0
8b06  bf 0x603682c
33c7  cmp/gt r12,r3
8b04  bf 0x603682c
4000  shll r0                     ; bound for y = 0x200
4c00  shll r12
30a7  cmp/gt r10,r0
8b00  bf 0x603682c
3ac7  cmp/gt r12,r10
000b  rts
0009  nop

.org 0x06020c28          ; 4-vertex emitter 0x06020B58 (PR saved at 0x06020B82): r1 = 0xE0 from 0x06020BC4
d002  mov.l 0x6020c34,r0
400b  jsr @r0
0009  nop
8be1  bf 0x6020bf4                ; reject the polygon
afce  bra 0x6020bd0               ; accept
0009  nop
.long 0x060367a0

.org 0x06020d32          ; 4-vertex emitter 0x06020C7C (PR saved at 0x06020C92): r1 = 0xE0 from 0x06020CD0
d003  mov.l 0x6020d40,r0
400b  jsr @r0
0009  nop
8be8  bf 0x6020d0c                ; reject the polygon
afcf  bra 0x6020cdc               ; accept
0009  nop
0009  nop                         ; padding before the literal
.long 0x060367a0

.org 0x06021f78          ; 4-vertex emitter (PR saved at 0x06021ED6): r1 = 0xE0 from 0x06021F76
d002  mov.l 0x6021f84,r0
400b  jsr @r0
0009  nop
8b36  bf 0x6021fee                ; reject the polygon
a023  bra 0x6021fca               ; accept
0009  nop
.long 0x060367a0

.org 0x060220e8          ; 4-vertex emitter (PR saved at 0x06022046): r1 = 0xE0 from 0x060220E6
d002  mov.l 0x60220f4,r0
400b  jsr @r0
0009  nop
8b3b  bf 0x6022168                ; reject the polygon
a023  bra 0x602213a               ; accept
0009  nop
.long 0x060367a0

.org 0x0602183e          ; point emitter (PR saved at 0x0602181A): r1 = 0x100 from 0x0602183C
d003  mov.l 0x602184c,r0
400b  jsr @r0
0009  nop
8b21  bf 0x602188a                ; reject the polygon
a005  bra 0x6021854               ; accept
0009  nop
0009  nop                         ; padding before the literal
.long 0x060367f8

.org 0x0602190a          ; point emitter (PR saved at 0x060218E6): r1 = 0x100 from 0x06021908
d003  mov.l 0x6021918,r0
400b  jsr @r0
0009  nop
8b27  bf 0x6021962                ; reject the polygon
a005  bra 0x6021920               ; accept
0009  nop
0009  nop                         ; padding before the literal
.long 0x060367f8

.org 0x06021ba6          ; sprite emitter (PR saved at 0x06021B2A): replaces mov.w 0x6021c38,r0 (0x100)
d003  mov.l 0x6021bb4,r0
400b  jsr @r0
0009  nop
8b2c  bf 0x6021c08                ; reject the polygon
a004  bra 0x6021bba               ; accept
0009  nop
0009  nop                         ; padding before the literal
.long 0x06036814

.org 0x06021cb6          ; sprite emitter (PR saved at 0x06021C4E): replaces mov.w 0x6021d46,r0 (0x100)
d003  mov.l 0x6021cc4,r0
400b  jsr @r0
0009  nop
8b33  bf 0x6021d26                ; reject the polygon
a004  bra 0x6021cca               ; accept
0009  nop
0009  nop                         ; padding before the literal
.long 0x06036814
