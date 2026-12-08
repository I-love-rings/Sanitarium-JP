# -*- coding: utf-8 -*-
"""動作確認用: ゲームフォルダの「試験用コピー」を作る（開発用）。

書き換わるファイルだけ実体をコピーし、残りはハードリンクにする（容量を使わない）。
ハードリンクしたファイルは元のゲームと同じ実体なので、試験用コピーの側で書き換えないこと。
  python make_testcopy.py gog <出力フォルダ>
  python make_testcopy.py amazon <出力フォルダ>
"""
import os
import shutil
import sys

SRC = {
    "gog": r"D:\GOG Galaxy\Games\Sanitarium",
    "amazon": r"D:\Amazon Games\Library\Sanitarium",
}
COPY = {
    "gog": {"Data/RES.000", "ScummVM/scummvm.exe", "sanitarium.ini"},
    "amazon": {"Data/EN/RES.000", "Asylum_EN.exe"},
}
SKIP_DIRS = ("ScummVM/", "redist", "sanitarium_soundtrack", "Data/DE", "Data/FR")


def main(kind, dst, src=None):
    src = src or SRC[kind]
    if os.path.exists(dst):
        shutil.rmtree(dst)
    for root, dirs, files in os.walk(src):
        rel = os.path.relpath(root, src).replace("\\", "/")
        rel = "" if rel == "." else rel + "/"
        if any(rel.startswith(s) for s in SKIP_DIRS):
            if not (kind == "gog" and rel == "ScummVM/"):
                continue
        os.makedirs(os.path.join(dst, rel), exist_ok=True)
        for f in files:
            r = rel + f
            if rel == "ScummVM/" and f != "scummvm.exe":
                continue
            s, t = os.path.join(src, r), os.path.join(dst, r)
            if r in COPY[kind]:
                shutil.copy2(s, t)
            else:
                os.link(s, t)
    print("ok", dst)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
