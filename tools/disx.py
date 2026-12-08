# -*- coding: utf-8 -*-
"""Asylum_EN.exe の逆アセンブル補助（調査用）。"""
import sys, struct, capstone
from pe import PE
EXE = r"D:/Amazon Games/Library/Sanitarium/Asylum_EN.exe"
D = open(EXE, "rb").read()
P = PE(D)
TEXT = [s for s in P.sections if s[0] == ".text"][0]
TBASE = P.image_base + TEXT[1]
TDATA = D[TEXT[3]:TEXT[3] + TEXT[4]]
MD = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
MD.detail = False
MD.skipdata = True
_ALL = None
def all_insns():
    global _ALL
    if _ALL is None:
        _ALL = list(MD.disasm(TDATA, TBASE))
    return _ALL
def dis(va, n=40):
    off = P.va2off(va)
    for i in MD.disasm(D[off:off + n * 8], va):
        print("%08x: %-30s %s %s" % (i.address, i.bytes.hex(), i.mnemonic, i.op_str))
        n -= 1
        if n <= 0: break
def callers(target):
    return [i.address for i in all_insns() if i.mnemonic == "call" and i.op_str == hex(target)]
def func_start(va):
    """直前の int3/ret パディング後を関数先頭とみなす（簡易）"""
    off = P.va2off(va)
    o = off
    while o > TEXT[3]:
        if D[o-1] in (0xCC,) and D[o-2] in (0xCC, 0xC3, 0xC2):
            return P.off2va(o)
        o -= 1
    return None
if __name__ == "__main__":
    dis(int(sys.argv[1], 16), int(sys.argv[2]) if len(sys.argv) > 2 else 40)
