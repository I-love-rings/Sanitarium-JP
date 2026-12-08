# -*- coding: utf-8 -*-
"""訳文（Unicode）→ ゲームに入れるバイト列（GBK）への変換。

ゲーム側（ScummVM の中国語版の仕組み、Amazon 版のフック）はどちらも GBK で文字を読むので、
日本語も GBK で表す。GBK に無い字は近い字に置き換える。
  ・(U+30FB) → ·(U+00B7, GBK A1A4)  … Amazon 版フックでは「・」の字形で描く
  〜(U+301C) → ～(U+FF5E)
"""
REPLACE = {
    "・": "·",  # ・
    "〜": "～",  # 〜
    "♪": "",        # ♪
    "ñ": "n", "Ñ": "N",
    "−": "－",  # −
    " ": " ",
}

# Amazon 版フックで字形を描くときに使う字（GBK を Unicode に戻した字と違う形にしたいもの）
GLYPH_OVERRIDE = {
    0xA1A4: "・",  # · → ・
}


def to_game(s):
    """訳文を GBK のバイト列へ。(bytes, 置き換えた字の一覧) を返す"""
    out = bytearray()
    bad = []
    for ch in s:
        ch2 = REPLACE.get(ch, ch)
        for c in ch2:
            if c == "\x01":
                out.append(1)
                continue
            try:
                b = c.encode("gbk")
            except UnicodeEncodeError:
                bad.append(c)
                b = b"?"
            out += b
    return bytes(out), bad


def codes(data):
    """GBK バイト列に現れる文字コードの集合（ASCII は 1 バイト値、2 バイト文字は lead<<8|trail）"""
    res = set()
    i = 0
    while i < len(data):
        c = data[i]
        if 0x81 <= c <= 0xFE and i + 1 < len(data):
            res.add((c << 8) | data[i + 1])
            i += 2
        else:
            res.add(c)
            i += 1
    return res
