; Unlock everything after the backup-RAM read path's existing post-load routine.
; Boot hook: the literal at 0x060205E8, used by jsr @r0 at 0x0602050C (delay slot nop). The original save-init function
; 0x0603523C runs first; the flags are then set in the save image 0x0609FA00-, so an old save cannot lock anything again.
; r0 is its return value, tested at 0x06020510: kept in r2. Values are the ones the game itself writes as rewards.
.org 0x06006390
4f22  sts.l pr,@-r15
d10b  mov.l 0x60063c0,r1
410b  jsr @r1
0009  nop
6203  mov r0,r2
d10a  mov.l 0x60063c4,r1
e0ff  mov #-1,r0
2102  mov.l r0,@r1                ; 0x0609FAA8: 32 characters
d109  mov.l 0x60063c8,r1
e001  mov #1,r0
8010  mov.b r0,@(0,r1)            ; 0x0609FB80: EXTRA OPTIONS in the options menu
8015  mov.b r0,@(5,r1)            ; 0x0609FB85: costumes on X / Z
8016  mov.b r0,@(6,r1)            ; 0x0609FB86: Mr. Meat (KUMACHAN with X)
8017  mov.b r0,@(7,r1)            ; 0x0609FB87: Palm Tree (KUMACHAN with Z)
8018  mov.b r0,@(8,r1)            ; 0x0609FB88: DEKU in training
7180  add #-128,r1
900c  mov.w 0x60063cc,r0
8111  mov.w r0,@(2,r1)            ; 0x0609FB02: 9 items of the EXTRA OPTIONS page
900b  mov.w 0x60063ce,r0
8112  mov.w r0,@(4,r1)            ; 0x0609FB04: nine courses completed
6023  mov r2,r0
4f26  lds.l @r15+,pr
000b  rts
0009  nop
.long 0x0603523C
.long 0x0609FAA8
.long 0x0609FB80
.word 0x07FF
.word 0x01FF
