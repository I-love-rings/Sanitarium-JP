#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GOG 版用: ScummVM 2026.4.0（公式 Windows 64bit 版）の Sanitarium 判定表を書き換える。

ScummVM の asylum エンジンは、中国語版（ZH_CHN）と判定したときだけ、GBK の文字列を
TTF フォント（fonts.dat 内の "NotoSansSC-Regular.otf"）で描く。日本語化した RES.000 を
中国語版「CD Patched」として判定させるため、判定表のその項目の RES.000 の md5 とサイズを
日本語化した RES.000 のものに書き換える（md5 の文字列 1 個と、サイズ 2 か所）。

  python scummvm_patch.py <元の scummvm.exe> <出力 exe> <日本語化した RES.000>
"""
import hashlib
import struct
import sys

SCUMMVM_SHA256 = None  # 版の確認は下の文字列とサイズで行う
ZH_MD5 = b"4e279f32d2a0e4099f3e174aa6dcf1e8"
ZH_SIZE = 208458


def patch(src, dst, res000):
    d = bytearray(open(src, "rb").read())
    res = open(res000, "rb").read()
    md5 = hashlib.md5(res).hexdigest().encode()
    if d.count(ZH_MD5) != 1:
        raise SystemExit("想定した ScummVM（2026.4.0）ではありません: md5 文字列が見つかりません")
    i = d.find(ZH_MD5)
    d[i:i + 32] = md5
    n = 0
    pat = struct.pack("<q", ZH_SIZE)
    # 判定表の項目 { "RES.000", 0, md5 へのポインタ, サイズ } のサイズ部分を探す
    imgbase = 0x140000000
    # md5 の仮想アドレス（.rdata のセクション表から計算）
    e = struct.unpack_from("<I", d, 0x3C)[0]
    nsec = struct.unpack_from("<H", d, e + 6)[0]
    optsz = struct.unpack_from("<H", d, e + 20)[0]
    st = e + 24 + optsz
    va = None
    for k in range(nsec):
        vs, sva, rs, rp = struct.unpack_from("<IIII", d, st + 40 * k + 8)
        if rp <= i < rp + rs:
            va = imgbase + sva + i - rp
    ptr = struct.pack("<Q", va)
    j = -1
    while True:
        j = d.find(ptr, j + 1)
        if j < 0:
            break
        if d[j + 8:j + 16] == pat:
            d[j + 8:j + 16] = struct.pack("<q", len(res))
            n += 1
    if n != 2:
        raise SystemExit("判定表のサイズが %d か所しか見つかりません（2 か所のはず）" % n)
    open(dst, "wb").write(d)
    print("patched: md5 %s size %d -> %s" % (md5.decode(), len(res), dst))


if __name__ == "__main__":
    patch(sys.argv[1], sys.argv[2], sys.argv[3])
