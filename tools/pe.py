# -*- coding: utf-8 -*-
"""最小限の PE 読み取り（ImageBase とセクション表、VA⇔ファイル位置の変換）。"""
import struct


class PE:
    def __init__(self, data):
        self.data = data
        e = struct.unpack_from("<I", data, 0x3C)[0]
        assert data[e:e + 4] == b"PE\0\0"
        nsec = struct.unpack_from("<H", data, e + 6)[0]
        optsz = struct.unpack_from("<H", data, e + 20)[0]
        opt = e + 24
        magic = struct.unpack_from("<H", data, opt)[0]
        self.is64 = magic == 0x20B
        self.image_base = struct.unpack_from("<Q", data, opt + 24)[0] if self.is64 else struct.unpack_from("<I", data, opt + 28)[0]
        self.sections = []
        so = opt + optsz
        for i in range(nsec):
            name = data[so:so + 8].rstrip(b"\0").decode("latin1")
            vsize, va, rsize, raw = struct.unpack_from("<IIII", data, so + 8)
            ch = struct.unpack_from("<I", data, so + 36)[0]
            self.sections.append((name, va, vsize, raw, rsize, ch))
            so += 40
        self.opt = opt
        self.pe_off = e
        self.sec_table = opt + optsz

    def off2va(self, off):
        for name, va, vs, raw, rs, ch in self.sections:
            if raw <= off < raw + rs:
                return self.image_base + va + off - raw
        return None

    def va2off(self, v):
        r = v - self.image_base
        for name, va, vs, raw, rs, ch in self.sections:
            if va <= r < va + max(vs, rs):
                return raw + r - va
        return None
