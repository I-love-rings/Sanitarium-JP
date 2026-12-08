#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RES.000（テキスト用リソースパック）から英語の文章を取り出して en_strings.json を作る。

RES.000 の形式: uint32 個数, uint32 オフセット×個数, 以降データ。各項目は NUL 終端の文字列
（4031 番以降の一部は文字列ではなくエンカウンタ用のバイナリ。これは対象外で、パッチ時もそのまま残す）。

テキストの中の制御:
  {N} {E} {H} {S} … 話者/種別の印（そのまま残す）
  \\x01            … 改行・区切り（JSON では "\\u0001"。訳文にも同じ位置に残す）

使い方: python extract_text.py <ゲームの Data フォルダ>/RES.000 [出力 json]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from respack import read_pack  # noqa: E402


def is_text(entry):
    s, nul, tail = entry.partition(b"\0")
    if not nul or tail:          # NUL 後ろにデータがあるのはバイナリ
        return False
    if s in (b"", b"\x01"):
        return False
    return all(c >= 0x20 or c == 1 for c in s)


def main():
    src = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "..", "work", "en_strings.json")
    entries = read_pack(src)
    rows = []
    for i, e in enumerate(entries):
        if is_text(e):
            s = e.partition(b"\0")[0].decode("cp1252")
            rows.append({"id": i, "key": "%04d" % i, "en": s})
    with open(out, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print("%d / %d 項目を書き出しました: %s" % (len(rows), len(entries), out))


if __name__ == "__main__":
    main()
