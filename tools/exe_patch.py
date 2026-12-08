#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Asylum_EN.exe（Amazon Games 版 Sanitarium）に日本語表示フック（hook/jp_hook.c）を組み込む。

- hook/jp_hook.obj（clang でビルドした COFF i386）を新しいセクション .jphook に置き、再配置を解決する。
- Text まわりの関数（SITES）の先頭を「jmp フック関数」に置き換える。元の命令列は照合する。
- 新セクションの中は絶対アドレスを使うので、exe の ASLR（DYNAMIC_BASE）を外す。
- 元の exe と、組み込んだ exe の差分を patch_data/asylum_en_exe.patch に書く（インストーラが使う）。

使い方:
  python exe_patch.py build                       # hook/jp_hook.c → hook/jp_hook.obj（clang が必要）
  python exe_patch.py patch <元の exe> <出力 exe>   # 組み込み＋差分ファイル作成

差分ファイルの形式（リトルエンディアン）:
  "SANEXE01" / uint32 元のサイズ / 20 バイト 元の SHA-1 / uint32 新しいサイズ / 20 バイト 新しい SHA-1 /
  uint32 件数 / 件数 × (uint32 位置, uint32 長さ, バイト列)
"""
import hashlib
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OBJ = os.path.join(ROOT, "hook", "jp_hook.obj")
SRC = os.path.join(ROOT, "hook", "jp_hook.c")
CLANG = os.environ.get("CLANG", r"D:\Games\SSF\clang.exe")
PATCH_OUT = os.path.join(ROOT, "patch_data", "asylum_en_exe.patch")

ORIG_SIZE = 552448
ORIG_SHA1 = "f6740335e7b2b0ada7681e5cd811c185f2ebe69c"

# (VA, 置き換えるバイト数, フック関数, 期待する元の命令列)
SITES = [
    (0x4439f0, 7, "jp_getwidth", ["push ebp", "mov ebp, esp", "push esi", "mov esi, dword ptr [ebp + 8]"]),
    (0x443a50, 6, "jp_getwidthn", ["push ebp", "mov ebp, esp", "mov eax, dword ptr [ebp + 8]"]),
    (0x443630, 6, "jp_draw", ["push ebp", "mov ebp, esp", "mov ecx, dword ptr [ebp + 8]"]),
    (0x443730, 7, "jp_drawn", ["push ebp", "mov ebp, esp", "push ecx", "mov eax, dword ptr [ebp + 8]"]),
    (0x4432c0, 6, "jp_wrap", ["push ebp", "mov ebp, esp", "sub esp, 0x14"]),
    (0x440c50, 6, "jp_playsound", ["push ebp", "mov ebp, esp", "sub esp, 0x18"]),
    (0x40e162, 7, "jp_frame", ["cmp dword ptr [0x457a40], 5"]),
    (0x43ef9b, 11, "jp_mouse_fix", ["mov ecx, dword ptr [0x453524]", "mov esi, eax", "add esp, 4"]),
    (0x41e8ed, 5, "jp_kwbox_stub", ["call 0x43e4c0"]),
]

# 単純なバイト置き換え (VA, 元のバイト, 新しいバイト)
# 設定の既定値: Movie_Subtitles / Interaction_Subtitles を「オン」に（push 0 → push 1）
BYTE_PATCHES = [
    # 会話（Encounter）の字幕を中央揃えでなく左揃えに（jp_wrap の centering 1 → 0）
    (0x42117e, bytes.fromhex("6a016a07"), bytes.fromhex("6a006a07")),
    (0x427020, bytes.fromhex("6a0068309c4400"), bytes.fromhex("6a0168309c4400")),
    (0x42702c, bytes.fromhex("6a0068409c4400"), bytes.fromhex("6a0168409c4400")),
]

SEC_NAME = b".jphook"


def build():
    cmd = [CLANG, "-target", "i686-pc-windows-msvc", "-O2", "-ffreestanding", "-fno-builtin",
           "-fno-stack-protector", "-mno-sse", "-fno-asynchronous-unwind-tables",
           "-I", os.path.join(ROOT, "hook"), "-c", SRC, "-o", OBJ]
    if os.environ.get("JP_DEBUG"):
        cmd.insert(1, "-DJP_DEBUG")
    subprocess.check_call(cmd)
    print("built", OBJ)


# ------------------------------------------------------------------ COFF
def read_coff(path):
    d = open(path, "rb").read()
    mach, nsec, _, symoff, nsym, optsz, _ = struct.unpack_from("<HHIIIHH", d, 0)
    assert mach == 0x14C, "not i386 object"
    secs = []
    for i in range(nsec):
        o = 20 + optsz + 40 * i
        name = d[o:o + 8].rstrip(b"\0")
        vsize, vaddr, rsize, rptr, relptr, _, nrel, _, ch = struct.unpack_from("<IIIIIIHHI", d, o + 8)
        data = d[rptr:rptr + rsize] if rptr else bytes(rsize)
        rels = [struct.unpack_from("<IIH", d, relptr + 10 * k) for k in range(nrel)]
        secs.append({"name": name, "data": bytearray(data), "size": rsize, "rels": rels, "ch": ch})
    strtab = symoff + 18 * nsym
    syms = []
    k = 0
    while k < nsym:
        o = symoff + 18 * k
        raw = d[o:o + 8]
        if raw[:4] == b"\0\0\0\0":
            so = struct.unpack_from("<I", raw, 4)[0]
            name = d[strtab + so:d.index(b"\0", strtab + so)]
        else:
            name = raw.rstrip(b"\0")
        val, secn, typ, cls, naux = struct.unpack_from("<IhHBB", d, o + 8)
        syms.append((name.decode("latin1"), val, secn, cls))
        for _ in range(naux):
            syms.append(None)
        k += 1 + naux
    return secs, syms


def link(base_va):
    """→ (bytes, {symbol: VA})。.text/.data/.rdata/.bss を順に並べる"""
    secs, syms = read_coff(OBJ)
    layout = {}
    blob = bytearray()
    for i, s in enumerate(secs):
        n = s["name"]
        if not (n.startswith(b".text") or n.startswith(b".data") or n.startswith(b".rdata") or n.startswith(b".bss")):
            continue
        while len(blob) % 16:
            blob.append(0)
        layout[i + 1] = len(blob)
        blob += s["data"]
    addr = {}
    for sy in syms:
        if sy and sy[2] > 0 and sy[2] in layout:
            addr[sy[0]] = base_va + layout[sy[2]] + sy[1]
    for i, s in enumerate(secs):
        if i + 1 not in layout:
            continue
        so = layout[i + 1]
        for off, symi, typ in s["rels"]:
            sy = syms[symi]
            if sy[2] > 0:
                tgt = base_va + layout[sy[2]] + sy[1]
            elif sy[0] in addr:
                tgt = addr[sy[0]]
            else:
                raise KeyError("unresolved symbol " + sy[0])
            p = so + off
            if typ == 0x06:  # DIR32
                v = struct.unpack_from("<I", blob, p)[0]
                struct.pack_into("<I", blob, p, (tgt + v) & 0xFFFFFFFF)
            elif typ == 0x14:  # REL32
                v = struct.unpack_from("<i", blob, p)[0]
                struct.pack_into("<i", blob, p, tgt + v - (base_va + p + 4))
            else:
                raise ValueError("reloc type %x" % typ)
    return bytes(blob), addr


# ------------------------------------------------------------------ PE
def patch(src, dst):
    import capstone
    orig = open(src, "rb").read()
    d = bytearray(orig)
    if len(d) != ORIG_SIZE or hashlib.sha1(orig).hexdigest() != ORIG_SHA1:
        raise SystemExit("Asylum_EN.exe が想定の版と違います（サイズ %d）" % len(d))
    e = struct.unpack_from("<I", d, 0x3C)[0]
    nsec = struct.unpack_from("<H", d, e + 6)[0]
    optsz = struct.unpack_from("<H", d, e + 20)[0]
    opt = e + 24
    base = struct.unpack_from("<I", d, opt + 28)[0]
    salign, falign = struct.unpack_from("<II", d, opt + 32)
    sizeofheaders = struct.unpack_from("<I", d, opt + 60)[0]
    sectab = opt + optsz
    last = sectab + 40 * (nsec - 1)
    lvs, lva = struct.unpack_from("<II", d, last + 8)
    newsec = sectab + 40 * nsec
    assert newsec + 40 <= sizeofheaders and not any(d[newsec:newsec + 40]), "no room for section header"
    # ASLR を外す（DYNAMIC_BASE）
    dllch = struct.unpack_from("<H", d, opt + 70)[0]
    struct.pack_into("<H", d, opt + 70, dllch & ~0x0040)
    va = (lva + lvs + salign - 1) // salign * salign
    blob, addr = link(base + va)
    vsize = len(blob) + 0x100
    rsize = (len(blob) + falign - 1) // falign * falign
    while len(d) % falign:
        d.append(0)
    rptr = len(d)
    d += blob + bytes(rsize - len(blob))
    struct.pack_into("<8sIIIIIIHHI", d, newsec, SEC_NAME, vsize, va, rsize, rptr, 0, 0, 0, 0, 0xE0000060)
    struct.pack_into("<H", d, e + 6, nsec + 1)
    struct.pack_into("<I", d, opt + 56, (va + vsize + salign - 1) // salign * salign)
    struct.pack_into("<I", d, opt + 64, 0)  # CheckSum
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)

    def va2off(v):
        r = v - base
        for i in range(nsec):
            o = sectab + 40 * i
            vs, sva, rs, rp = struct.unpack_from("<IIII", d, o + 8)
            if sva <= r < sva + max(vs, rs):
                return rp + r - sva
        raise ValueError(hex(v))
    for site, n, fn, expect in SITES:
        off = va2off(site)
        ins = list(md.disasm(bytes(d[off:off + n]), site))
        got = ["%s %s" % (i.mnemonic, i.op_str) if i.op_str else i.mnemonic for i in ins]
        total = sum(i.size for i in ins)
        if got != expect or total != n:
            raise SystemExit("命令が想定と違います: %x %s" % (site, got))
        tgt = addr["_" + fn]
        d[off:off + n] = b"\xE9" + struct.pack("<i", tgt - (site + 5)) + b"\xCC" * (n - 5)
    for site, old, new in BYTE_PATCHES:
        off = va2off(site)
        if bytes(d[off:off + len(old)]) != old:
            raise SystemExit("バイト列が想定と違います: %x" % site)
        d[off:off + len(new)] = new
    open(dst, "wb").write(d)
    with open(os.path.join(ROOT, "work", "hook_symbols.txt"), "w") as f:
        for kv in sorted(addr.items()):
            f.write("%s %#x\n" % kv)
    write_diff(orig, bytes(d))
    print("patched %d sites -> %s (.jphook at %#x, %d bytes)" % (len(SITES), dst, base + va, len(blob)))


def write_diff(a, b):
    recs = []
    i = 0
    n = min(len(a), len(b))
    while i < n:
        if a[i] != b[i]:
            j = i
            while j < n and (a[j] != b[j] or (j + 8 < n and a[j:j + 8] != b[j:j + 8])):
                j += 1
            recs.append((i, b[i:j]))
            i = j
        else:
            i += 1
    if len(b) > len(a):
        recs.append((len(a), b[len(a):]))
    out = bytearray(b"SANEXE01")
    out += struct.pack("<I", len(a)) + hashlib.sha1(a).digest()
    out += struct.pack("<I", len(b)) + hashlib.sha1(b).digest()
    out += struct.pack("<I", len(recs))
    for off, data in recs:
        out += struct.pack("<II", off, len(data)) + data
    os.makedirs(os.path.dirname(PATCH_OUT), exist_ok=True)
    open(PATCH_OUT, "wb").write(out)
    print("diff %d records, %d bytes -> %s" % (len(recs), len(out), PATCH_OUT))


if __name__ == "__main__":
    if sys.argv[1] == "build":
        build()
    elif sys.argv[1] == "patch":
        patch(sys.argv[2], sys.argv[3])
