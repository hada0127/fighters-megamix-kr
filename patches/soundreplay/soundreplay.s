; Fix of a hang of the original game: playback of the recorded sound commands, 0x06018388 (docs/qa/D1.md, section 8).
; It copies one slot of the replay ring (counts 0x060A3200, commands 0x060A3340) to the command queue (0x060E1019, 0x060E1094).
; A recorded count is 0, 4, 8, 12 or 16; a slot that was never recorded holds FF. (count + 1) & 0x1C keeps the first five
; and makes FF 0. Room for the two instructions: the indexed load and the delay slot of rts. All registers end as before.
.org 0x06018390
002c  mov.b @(r0,r2),r0
7001  add #1,r0
c91c  and #28,r0
2100  mov.b r0,@r1
d009  mov.l 0x60183c0,r0
d10a  mov.l 0x60183c4,r1
4208  shll2 r2
4208  shll2 r2
302c  add r2,r0
6206  mov.l @r0+,r2
6306  mov.l @r0+,r3
6406  mov.l @r0+,r4
6506  mov.l @r0+,r5
2122  mov.l r2,@r1
1131  mov.l r3,@(4,r1)
1142  mov.l r4,@(8,r1)
000b  rts
1153  mov.l r5,@(12,r1)
