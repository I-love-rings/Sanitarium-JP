# -*- coding: utf-8 -*-
"""配布用 zip を作る。

  python make_release.py [--version 1.0.0]

patch_data/ は build_patch.py（訳文）と exe_patch.py patch（Amazon 版 exe の差分）で先に作っておく。
出力: 配布用/Sanitarium_JP_Patch_v<版>/ と 同名の .zip
  SanitariumJP_Patch.exe            インストーラ（installer/Installer.cs を .NET Framework 4 の csc でビルド）
  アンインストール.bat
  patch_data/sanitarium_ja.dat      訳文（英語の原文は含まない）
  patch_data/asylum_en_exe.patch    Asylum_EN.exe（Amazon Games 版）への差分
  patch_data/DotGothic16-jp.ttf     GOG 版（ScummVM）用のフォント
  README.txt / LICENSE.txt / fonts/DotGothic16_OFL.txt
ScummVM の zip は含めない（インストーラがダウンロードする）。
"""
import argparse
import os
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CSC = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
EXE = "SanitariumJP_Patch.exe"
DATA = ("sanitarium_ja.dat", "asylum_en_exe.patch", "DotGothic16-jp.ttf")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="1.0.0")
    a = ap.parse_args()

    name = "Sanitarium_JP_Patch_v" + a.version
    out = os.path.join(ROOT, "配布用", name)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, "patch_data"))
    os.makedirs(os.path.join(out, "fonts"))
    for rel in DATA:
        src = os.path.join(ROOT, "patch_data", rel)
        if not os.path.exists(src):
            sys.exit("patch_data/%s がありません" % rel)
        shutil.copy(src, os.path.join(out, "patch_data", rel))

    exe = os.path.join(out, EXE)
    r = subprocess.run([CSC, "/nologo", "/codepage:65001", "/optimize+", "/target:exe",
                        "/r:System.IO.Compression.dll", "/out:" + exe,
                        os.path.join(ROOT, "installer", "Installer.cs")], capture_output=True)
    if r.returncode != 0:
        sys.exit(r.stdout.decode("cp932", "replace") + r.stderr.decode("cp932", "replace"))

    with open(os.path.join(out, "アンインストール.bat"), "w", encoding="cp932", newline="\r\n") as f:
        f.write('@echo off\n"%~dp0' + EXE + '" /u\n')
    shutil.copy(os.path.join(ROOT, "docs", "README_dist.txt"), os.path.join(out, "README.txt"))
    shutil.copy(os.path.join(ROOT, "LICENSE"), os.path.join(out, "LICENSE.txt"))
    shutil.copy(os.path.join(ROOT, "fonts", "DotGothic16_OFL.txt"), os.path.join(out, "fonts", "DotGothic16_OFL.txt"))

    zp = out + ".zip"
    if os.path.exists(zp):
        os.remove(zp)
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for base, _, names in os.walk(out):
            for nm in sorted(names):
                full = os.path.join(base, nm)
                z.write(full, os.path.join(name, os.path.relpath(full, out)))
    print("作成しました: " + zp)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
