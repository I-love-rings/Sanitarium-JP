#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""訳文からパッチデータを作る。

  translation/translation_ja.json（＋ manual_ja.json）
    → patch_data/sanitarium_ja.dat   … 項目番号ごとの日本語（GBK）。インストーラが RES.000 に組み込む
    → hook/jp_glyphs.h               … Amazon 版フック用の字形（使う字だけ、DotGothic16 16px）
    → work/charset.txt               … 使っている字の一覧

  python build_patch.py [--res 元のRES.000 --out 出力RES.000]   # 動作確認用に RES.000 も作る

sanitarium_ja.dat の形式（リトルエンディアン）:
  "SANJA001" / uint32 元の RES.000 の項目数 / uint32 件数 / 件数 × (uint16 項目番号, uint16 バイト数, バイト列)
英語の原文は含まない。
"""
import argparse
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import jptext  # noqa: E402
from respack import read_pack  # noqa: E402

FONT = os.path.join(ROOT, "fonts", "DotGothic16-Regular.ttf")
CELL_TOP = 3   # 16px で描いたときの上端（この行から JP_CELL_H 行を切り出す）
CELL_H = 18
RES000_ENTRIES = 4112


def load_translation():
    tj = os.path.join(ROOT, "translation", "translation_ja.json")
    if not os.path.exists(tj):
        # 公開リポジトリ: 英語の原文を含む translation_ja.json の代わりに、項目番号ごとの訳文 strings_ja.json を使う
        sj = json.load(open(os.path.join(ROOT, "translation", "strings_ja.json"), encoding="utf-8"))
        return {int(k): v for k, v in sj.items()}
    data = json.load(open(tj, encoding="utf-8"))
    manual_path = os.path.join(ROOT, "translation", "manual_ja.json")
    manual = {}
    if os.path.exists(manual_path):
        manual = {k: v for k, v in json.load(open(manual_path, encoding="utf-8-sig")).items() if not k.startswith("_") and v}
    out = {}
    for r in data:
        ja = manual.get(r["key"], r.get("ja") or "")
        if not ja or ja == r["en"]:
            continue
        out[int(r["id"])] = ja
    return out


def load_ambient():
    """周りのキャラの声の字幕（translation/ambient_ja.json）→ [(サウンドの ResourceId, 項目番号, 訳文)]。
    訳文は RES.000 の末尾（RES000_ENTRIES 番から）に足す。"""
    path = os.path.join(ROOT, "translation", "ambient_ja.json")
    if not os.path.exists(path):
        return []
    rows = [r for r in json.load(open(path, encoding="utf-8")) if isinstance(r, dict) and r.get("ja")]
    out = []
    for k, r in enumerate(sorted(rows, key=lambda r: r["snd"])):
        pk, idx = r["snd"].split(":")
        pack = int(pk.split(".")[1])
        out.append((0x80000000 | (pack << 16) | int(idx), RES000_ENTRIES + k, r["ja"]))
    return sorted(out)


def write_ambient_header(amb, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("/* build_patch.py が自動生成（周りのキャラの声の字幕表: サウンドの ResourceId → RES.000 の項目番号） */\n")
        f.write("#define AMB_N %d\n" % len(amb))
        f.write("static const u32 amb_snd[%d] = {%s};\n" % (max(1, len(amb)), ", ".join("0x%08Xu" % a[0] for a in amb) or "0"))
        f.write("static const u16 amb_txt[%d] = {%s};\n" % (max(1, len(amb)), ", ".join(str(a[1]) for a in amb) or "0"))


def build_dat(tr):
    items = []
    bad_all = {}
    for i in sorted(tr):
        b, bad = jptext.to_game(tr[i])
        for c in bad:
            bad_all.setdefault(c, []).append(i)
        items.append((i, b))
    blob = bytearray(b"SANJA001")
    blob += struct.pack("<II", RES000_ENTRIES, len(items))
    for i, b in items:
        blob += struct.pack("<HH", i, len(b) + 1) + b + b"\0"
    return bytes(blob), items, bad_all


def apply_dat(res_bytes, dat):
    """インストーラと同じ処理（Python 版）。元の RES.000 + dat → 新しい RES.000"""
    assert dat[:8] == b"SANJA001"
    n_entries, n = struct.unpack_from("<II", dat, 8)
    o = 16
    rep = {}
    for _ in range(n):
        i, ln = struct.unpack_from("<HH", dat, o)
        rep[i] = dat[o + 4:o + 4 + ln]
        o += 4 + ln
    cnt0 = struct.unpack_from("<I", res_bytes, 0)[0]
    assert cnt0 == n_entries
    offs = list(struct.unpack_from("<%dI" % cnt0, res_bytes, 4)) + [len(res_bytes)]
    cnt = max([cnt0] + [i + 1 for i in rep])  # 追加の項目（周りの声の字幕）は末尾に足す
    entries = [rep.get(i, res_bytes[offs[i]:offs[i + 1]] if i < cnt0 else b"\0") for i in range(cnt)]
    head = 4 + 4 * cnt
    out = bytearray(struct.pack("<I", cnt))
    pos = head
    table = []
    for e in entries:
        table.append(pos)
        pos += len(e)
    out += struct.pack("<%dI" % cnt, *table)
    for e in entries:
        out += e
    return bytes(out)


def render_glyphs(codes):
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(FONT, 16)
    rows = []
    for code in sorted(codes):
        if code < 0x20 or code == 0x7f:
            continue
        if code < 0x80:
            ch = chr(code)
        else:
            ch = jptext.GLYPH_OVERRIDE.get(code) or bytes([code >> 8, code & 0xFF]).decode("gbk")
        adv = int(round(font.getlength(ch)))
        adv = 8 if adv <= 8 else 16
        im = Image.new("L", (24, 24), 0)
        ImageDraw.Draw(im).text((0, 0), ch, font=font, fill=255)
        bits = []
        for y in range(CELL_TOP, CELL_TOP + CELL_H):
            v = 0
            for x in range(16):
                if im.getpixel((x, y)) > 127:
                    v |= 0x8000 >> x
            bits.append(v)
        rows.append((code, adv, bits, ch))
    return rows


def write_header(rows, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("/* build_patch.py が自動生成（DotGothic16 16px, SIL Open Font License 1.1） */\n")
        f.write("#define JP_NGLYPH %d\n#define JP_CELL_H %d\n" % (len(rows), CELL_H))
        f.write("static const u16 jp_codes[JP_NGLYPH] = {\n")
        for k in range(0, len(rows), 12):
            f.write("  " + ", ".join("0x%04X" % r[0] for r in rows[k:k + 12]) + ",\n")
        f.write("};\nstatic const u8 jp_adv[JP_NGLYPH] = {\n")
        for k in range(0, len(rows), 24):
            f.write("  " + ", ".join(str(r[1]) for r in rows[k:k + 24]) + ",\n")
        f.write("};\nstatic const u16 jp_bits[JP_NGLYPH][JP_CELL_H] = {\n")
        for code, adv, bits, ch in rows:
            f.write("  {%s},\n" % ", ".join("0x%04X" % b for b in bits))
        f.write("};\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", help="元の RES.000（指定すると --out に日本語化した RES.000 を書く）")
    ap.add_argument("--out")
    args = ap.parse_args()

    tr = load_translation()
    if os.path.exists(os.path.join(ROOT, "translation", "translation_ja.json")):
        # 公開用の訳文（英語の原文を含まない）を書き出す
        with open(os.path.join(ROOT, "translation", "strings_ja.json"), "w", encoding="utf-8") as f:
            json.dump({"%04d" % k: tr[k] for k in sorted(tr)}, f, ensure_ascii=False, indent=0)
    amb = load_ambient()
    for snd, tid, ja in amb:
        tr[tid] = ja
    write_ambient_header(amb, os.path.join(ROOT, "hook", "jp_ambient.h"))
    print("周りの声の字幕 %d 件 → hook/jp_ambient.h" % len(amb))
    dat, items, bad = build_dat(tr)
    os.makedirs(os.path.join(ROOT, "patch_data"), exist_ok=True)
    open(os.path.join(ROOT, "patch_data", "sanitarium_ja.dat"), "wb").write(dat)
    print("訳文 %d 件 → patch_data/sanitarium_ja.dat（%d バイト）" % (len(items), len(dat)))
    if bad:
        print("GBK に無い字（? に置換）:", {c: v[:5] for c, v in bad.items()})

    codes = set(range(0x20, 0x7f))
    for i, b in items:
        codes |= jptext.codes(b)
    codes.add(0xA3BF)  # ？（無い字の代わり）
    rows = render_glyphs(codes)
    write_header(rows, os.path.join(ROOT, "hook", "jp_glyphs.h"))
    with open(os.path.join(ROOT, "work", "charset.txt"), "w", encoding="utf-8") as f:
        f.write("".join(r[3] for r in rows if r[0] >= 0x80))
    print("字形 %d 字 → hook/jp_glyphs.h" % len(rows))

    if args.res:
        res = open(args.res, "rb").read()
        out = apply_dat(res, dat)
        open(args.out, "wb").write(out)
        import hashlib
        print("RES.000 → %s（%d バイト, md5 %s）" % (args.out, len(out), hashlib.md5(out).hexdigest()))


if __name__ == "__main__":
    main()
