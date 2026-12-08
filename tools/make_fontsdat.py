# -*- coding: utf-8 -*-
"""GOG 版（ScummVM）用のフォント。

ScummVM の asylum エンジンは中国語版のとき、fonts.dat → fonts-cjk.dat の順に "NotoSansSC-Regular.otf" を探し、
16px で使う（extrapath にある方が先）。公式の fonts.dat には入っていないので、extrapath に置いた
fonts-cjk.dat の中の "NotoSansSC-Regular.otf" が使われる。

  python make_fontsdat.py font <出力 ttf>
      DotGothic16 の U+00B7（GBK の「·」）を U+30FB（・）の字形に割り当て直したもの
      （SIL OFL 1.1 の範囲での改変）。配布物の patch_data/DotGothic16-jp.ttf。
  python make_fontsdat.py cjk <scummvm.exe> <DotGothic16-jp.ttf> <出力 fonts-cjk.dat>
      scummvm.exe に内蔵の fonts-cjk.dat を取り出し、NotoSansSC-Regular.otf だけ差し替える
      （インストーラと同じ処理。日本語 GUI 用の NotoSansJP などはそのまま残る）。
"""
import io
import os
import struct
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TARGET = "NotoSansSC-Regular.otf"


def make_font(out):
    from fontTools.ttLib import TTFont
    f = TTFont(os.path.join(ROOT, "fonts", "DotGothic16-Regular.ttf"))
    for t in f["cmap"].tables:
        if t.isUnicode() and 0x30FB in t.cmap:
            t.cmap[0xB7] = t.cmap[0x30FB]
    f.save(out)
    print("wrote", out)


def embedded_cjk(exe):
    """scummvm.exe の中の fonts-cjk.dat（zip）を取り出す"""
    d = open(exe, "rb").read()
    i = d.find(b"PK\x01\x02")
    while i >= 0:
        ln = struct.unpack_from("<H", d, i + 28)[0]
        if d[i + 46:i + 46 + ln] == TARGET.encode():
            break
        i = d.find(b"PK\x01\x02", i + 4)
    if i < 0:
        raise SystemExit("fonts-cjk.dat が見つかりません")
    e = d.find(b"PK\x05\x06", i)
    size, off = struct.unpack_from("<II", d, e + 12)
    start = e - size - off
    clen = struct.unpack_from("<H", d, e + 20)[0]
    return d[start:e + 22 + clen]


def make_cjk(exe, font, out):
    src = zipfile.ZipFile(io.BytesIO(embedded_cjk(exe)))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            if info.filename == TARGET:
                continue
            z.writestr(info, src.read(info.filename))
        z.write(font, TARGET)
    print("wrote", out)


if __name__ == "__main__":
    if sys.argv[1] == "font":
        make_font(sys.argv[2])
    elif sys.argv[1] == "cjk":
        make_cjk(sys.argv[2], sys.argv[3], sys.argv[4])
