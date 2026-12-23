; U1: run after the backup-RAM read path's existing post-load routine.
; Boot hook: the literal at 0x060205E8, used by jsr @r0 at 0x0602050C.
; The original jsr delay slot is nop. Call the original save-init function
; 0x0603523C first, then grant every character, option, and course bit.
; r0 is its return value, tested at 0x06020510, so preserve it in r2.
; PR is saved across the nested call.
.org 0x06036760
4f22  sts.l pr,@-r15
d108  mov.l 0x6036784,r1
410b  jsr @r1
0009  nop
6203  mov r0,r2
d107  mov.l 0x6036788,r1
e0ff  mov #-1,r0
2102  mov.l r0,@r1
d106  mov.l 0x603678c,r1
900f  mov.w 0x6036794,r0
2101  mov.w r0,@r1
d106  mov.l 0x6036790,r1
900d  mov.w 0x6036796,r0
2101  mov.w r0,@r1
6023  mov r2,r0
4f26  lds.l @r15+,pr
000b  rts
0009  nop
.long 0x0603523C
.long 0x0609FAA8
.long 0x0609FB02
.long 0x0609FB04
.word 0x07FF
.word 0x01FF
