# -*- coding: utf-8 -*-
"""Sanitarium の画像リソース（GraphicResource）を読む。"""
import struct
def parse(raw):
    flags = struct.unpack_from("<I", raw, 4)[0]
    content = struct.unpack_from("<I", raw, 8)[0]
    n = struct.unpack_from("<h", raw, 0x18)[0]
    maxw = struct.unpack_from("<h", raw, 0x1a)[0]
    frames = []
    for i in range(n):
        o = struct.unpack_from("<I", raw, 0x1c + 4 * i)[0]
        p = content + o
        size, fl, x, y, h, w = struct.unpack_from("<IIhhhh", raw, p)
        frames.append(dict(x=x, y=y, h=h, w=w, size=size, flag=fl, data=raw[p + 16:p + 16 + w * h]))
    return dict(flags=flags, maxw=maxw, frames=frames, n=n)
