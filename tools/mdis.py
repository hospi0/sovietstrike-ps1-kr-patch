# -*- coding: utf-8 -*-
"""SLUS_000.61 MIPS 역어셈(capstone, 2026-12-09, stp-ps1 mdis.py 를 옮김). 적재·머리는 PS-X EXE 머리에서.
  python tools/mdis.py 0x80012345 [바이트 수 16진]
  python tools/mdis.py fe 0x800A1234 [n] → 프런트엔드 덧붙이 FENDCD.OVL(적재 0x80097F44 = 불러오기 0x8001EC00 의 a2(@0x8005A714), 2026-12-09)"""
import os, sys, struct, capstone
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d = open(os.path.join(ROOT, 'work', 'disc0', 'SLUS_000.61'), 'rb').read()
BASE = struct.unpack_from('<I', d, 0x18)[0]; HDR = 0x800
OVL = {'fe': ('FENDCD.OVL', 0x80097F44), 'game': ('GAMECD.OVL', 0x80097F44)}
if __name__ == '__main__':
    if sys.argv[1] in OVL:
        nm, BASE = OVL[sys.argv.pop(1)]; d = open(os.path.join(ROOT, 'work', 'disc0', 'DATA', nm), 'rb').read(); HDR = 0
    a = int(sys.argv[1], 16); n = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0x80
    off = a - BASE + HDR
    md = capstone.Cs(capstone.CS_ARCH_MIPS, capstone.CS_MODE_MIPS32 + capstone.CS_MODE_LITTLE_ENDIAN)
    for ins in md.disasm(d[off:off + n], a):
        print('%08x  %-9s %s' % (ins.address, ins.mnemonic, ins.op_str))
