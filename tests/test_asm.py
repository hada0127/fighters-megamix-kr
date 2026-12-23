"""tools/asm/sh2asm.py tests on a synthetic fixture (no game data). Needs capstone 5.
Run: python -m unittest discover -s tests"""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools', 'asm'))
import sh2asm  # noqa: E402

FIXTURE = """\
; hook-shaped fixture: nop, delay-slot branches, PC-relative literal, data, two segments
.org 0x06036760
4f22  sts.l pr,@-r15
d102  mov.l 0x0603676C,r1      ; literal below
410b  jsr @r1
0009  nop                      ; delay slot
a002  bra 0x06036770
4f26  lds.l @r15+,pr           ; delay slot
.long 0x0602A8D4               ; 0x0603676C
8bfe  bf 0x06036770            ; branch to self
e0ff  mov #-1, r0
000b  rts
0009  nop
.org 0x06036800
bffe  bsr 0x06036800
.word 0x1234
"""
WANT = [(0x06036760, bytes.fromhex('4f22d102410b0009a0024f260602a8d48bfee0ff000b0009')),
        (0x06036800, bytes.fromhex('bffe1234'))]


class AsmTest(unittest.TestCase):
    def test_fixture_bytes(self):
        self.assertEqual(sh2asm.assemble(FIXTURE), WANT)

    def _fails(self, src, needle):
        with self.assertRaises(sh2asm.AsmError) as cm:
            sh2asm.assemble(src)
        self.assertIn(needle, str(cm.exception))

    def test_wrong_mnemonic(self):
        self._fails('.org 0x06000000\n0009  rts\n', 'disassembles to "nop"')

    def test_wrong_branch_target(self):
        self._fails('.org 0x06000000\na001  bra 0x06000008\n', 'line 2')

    def test_wrong_literal_target(self):
        self._fails('.org 0x06000002\nd100  mov.l 0x06000006,r1\n', 'mov.l 0x6000004,r1')

    def test_invalid_opcode(self):
        self._fails('.org 0x06000000\nffff  nop\n', 'not a valid SH-2 instruction')

    def test_odd_address(self):
        self._fails('.org 0x06000001\n0009  nop\n', 'odd address')

    def test_unaligned_long(self):
        self._fails('.org 0x06000002\n.long 1\n', 'unaligned')

    def test_missing_org(self):
        self._fails('0009  nop\n', 'no .org')

    def test_cli(self):
        tool = os.path.join(os.path.dirname(__file__), '..', 'tools', 'asm', 'sh2asm.py')
        with tempfile.TemporaryDirectory() as d:
            good, bad = os.path.join(d, 'good.s'), os.path.join(d, 'bad.s')
            for path, text in ((good, FIXTURE), (bad, '.org 0x06000000\n0009  rts\n')):
                with open(path, 'w') as f:
                    f.write(text)
            r = subprocess.run([sys.executable, tool, good], capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.split()),
                             (0, ['06036760', WANT[0][1].hex(), '06036800', WANT[1][1].hex()]))
            r = subprocess.run([sys.executable, tool, bad], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn('line 2', r.stderr)


if __name__ == '__main__':
    unittest.main()
