#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sanitarium 日本語化 - Ollama 翻訳スクリプト（PLaMo 2 Translate 用）

work/en_strings.json（extract_text.py で RES.000 から取り出した英語原文）を Ollama の翻訳専用モデル
mitmul/plamo-2-translate で日本語に翻訳し、translation/translation_ja.json を作成・更新します。
（Sir Whoopass 日本語化パッチのスクリプトを Sanitarium 用に調整したもの）

表記揺れ対策
  1. 固有名詞フェーズ: キャラ名・地名・アイテム名・ステータス名など「名詞だけの項目」を先に翻訳し、
     auto_glossary_ja.tsv（自動用語集）に登録します。
  2. 本文フェーズ: glossary_ja.tsv（手動用語集・最優先）と自動用語集の英語を、翻訳前に保護トークンへ置換し、
     翻訳後に確定済みの訳語へ戻します → 同じ名詞は必ず同じ表記になります。
  3. 後処理: normalize_ja.tsv のルール（全角/半角・記号など）を全訳文に適用します。
  4. レポート: consistency_report.txt に表記揺れの疑い（カタカナ語の揺れ、用語集の訳語が入っていない訳文）を出力。

その他
  - {N} {E} {H} {S}（話者の印）はトークンで保護し、翻訳後に検証。末尾の \x01（区切り）は外して訳し、戻す。
  - クレジットの人名（先頭が空白 5 個の項目）は訳さずそのまま。
  - 途中保存・再開対応（訳済みはスキップ。--force で上書き）。標準ライブラリのみで動作。

使い方（例）
  python ollama_translate.py                    # 固有名詞 → 本文 → 後処理 → レポート を順に実行
  python ollama_translate.py --limit 30         # お試し
  python ollama_translate.py --only dialogue. --force   # dialogue.* だけ再翻訳
  python ollama_translate.py --normalize-only   # 翻訳せず後処理とレポートだけ（手修正後などに）
"""
import argparse
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_MODEL = "mitmul/plamo-2-translate:Q4_K_M"

TOKEN_STYLES = [  # 保護トークンの形式（失敗したら次の形式で再挑戦）
    ("[[%d]]", re.compile(r"\[\[(\d+)\]\]")),
    ("{%d}", re.compile(r"\{(\d+)\}")),
    ("<%d>", re.compile(r"<(\d+)>")),
]
TAG_RE = re.compile(r"</?[A-Za-z][^<>]*>")

# 名詞だけの項目（固有名詞フェーズで先に訳して用語集にする）
NAME_KEY_RE = re.compile(
    r"^(actor(\.[^.]+){1,2}|scene\.[^.]+(\.name)?|poi\.[^.]+(\.name)?|item\.[^.]+\.name|"
    r"statusEffect\.[^.]+\.(title|name)|stat\.[^.]+\.(title|name))$")


# ---------------------------------------------------------------- 保護トークン
def find_protected(text):
    spans, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == "{":
            depth, j = 0, i
            while j < n:
                if text[j] == "{":
                    depth += 1
                elif text[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            if j < n:
                spans.append((i, j + 1, None))
                i = j + 1
                continue
        elif c == "<":
            m = TAG_RE.match(text, i)
            if m:
                spans.append((i, m.end(), None))
                i = m.end()
                continue
        elif c == "\n":
            spans.append((i, i + 1, None))
        elif text.startswith("\\n", i):
            spans.append((i, i + 2, None))
            i += 2
            continue
        i += 1
    return spans


def glossary_spans(text, glossary_re, glossary_map, taken):
    """用語集の英語（長い順・大文字小文字区別・単語境界）を保護対象にする。置換後の値は訳語"""
    out = []
    if glossary_re is None:
        return out
    for m in glossary_re.finditer(text):
        s, e = m.span()
        if any(s < te and e > ts for ts, te, _ in taken):
            continue
        out.append((s, e, glossary_map[m.group(0)]))
    return out


def mask(text, style, glossary_re=None, glossary_map=None):
    fmt = TOKEN_STYLES[style][0]
    spans = find_protected(text)
    spans += glossary_spans(text, glossary_re, glossary_map, spans)
    spans.sort()
    tokens, out, last = [], [], 0
    for s, e, repl in spans:
        out.append(text[last:s])
        out.append(fmt % len(tokens))
        tokens.append(text[s:e] if repl is None else repl)
        last = e
    out.append(text[last:])
    return "".join(out), tokens


def unmask(text, tokens, style):
    rx = TOKEN_STYLES[style][1]
    found = [int(x) for x in rx.findall(text)]
    if sorted(found) != list(range(len(tokens))):
        return None
    return rx.sub(lambda m: tokens[int(m.group(1))], text)


def needs_translation(text):
    if text.startswith("     "):
        return False
    masked, _ = mask(text, 0)
    return re.search(r"[A-Za-z]{2,}", TOKEN_STYLES[0][1].sub("", masked)) is not None


# ---------------------------------------------------------------- 用語集
def load_tsv(path):
    rows = []
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if not line or line.startswith("#") or "\t" not in line:
                    continue
                a, b = line.split("\t", 1)
                if a.strip() and b.strip():
                    rows.append((a.strip(), b.strip()))
    return rows


def build_glossary(manual_rows, auto_rows):
    g = {}
    for en, ja in auto_rows:
        g[en] = ja
    for en, ja in manual_rows:  # 手動用語集が優先
        g[en] = ja
    if not g:
        return None, {}
    keys = sorted(g, key=len, reverse=True)
    rx = re.compile(r"(?<![A-Za-z0-9])(?:%s)(?![A-Za-z0-9])" % "|".join(re.escape(k) for k in keys))
    return rx, g


# ---------------------------------------------------------------- Ollama
def plamo(args, text):
    prompt = ("<|plamo:op|>dataset\ntranslation\n"
              "<|plamo:op|>input lang=English\n%s\n"
              "<|plamo:op|>output lang=Japanese\n" % text)
    body = {
        "model": args.model, "prompt": prompt, "raw": True, "stream": False,
        "options": {"temperature": 0, "repeat_penalty": 1, "seed": 0,
                    "num_ctx": args.num_ctx, "num_predict": 2048, "stop": ["<|plamo:op|>"]},
    }
    req = urllib.request.Request(args.host.rstrip("/") + "/api/generate",
                                 data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=args.timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    return data.get("response", "").strip("\n").strip()


def translate_one(args, en, glossary_re, glossary_map):
    if en.endswith("\x01"):
        r = translate_one(args, en[:-1], glossary_re, glossary_map)
        return None if r is None else r + "\x01"
    if en.startswith("     "):  # クレジットの人名
        return en
    for style in range(len(TOKEN_STYLES)):
        masked, tokens = mask(en, style, glossary_re, glossary_map)
        if not re.search(r"[A-Za-z]{2,}", TOKEN_STYLES[style][1].sub("", masked)):
            # 訳す英語が残っていない（用語と変数だけ）→ そのまま戻す
            return unmask(masked, tokens, style)
        try:
            out = plamo(args, masked)
        except Exception as ex:
            print("  ! Ollama エラー: %s" % ex, file=sys.stderr)
            time.sleep(2)
            continue
        if not out:
            continue
        res = unmask(out, tokens, style)
        if res is not None:
            return res
    return None


# ---------------------------------------------------------------- 後処理
def to_fullwidth_kana(s):
    # 半角カナ → 全角カナ（英数字は触らない）
    return re.sub(r"[｡-ﾟ]+", lambda m: unicodedata.normalize("NFKC", m.group(0)), s)


def to_halfwidth_alnum(s):
    return re.sub(r"[０-９Ａ-Ｚａ-ｚ]",
                  lambda m: chr(ord(m.group(0)) - 0xFEE0), s)


def normalize(s, rules):
    if not s:
        return s
    # 保護部分（変数・タグ）は対象外
    parts, last, out = find_protected(s), 0, []
    for st, en, _ in parts:
        out.append(("t", s[last:st]))
        out.append(("p", s[st:en]))
        last = en
    out.append(("t", s[last:]))
    res = []
    for kind, seg in out:
        if kind == "t":
            seg = to_halfwidth_alnum(to_fullwidth_kana(seg))
            for pat, rep in rules:
                seg = pat.sub(rep, seg)
        res.append(seg)
    return "".join(res)


def load_rules(path):
    """正規表現<TAB>置換文字列（空白も含めそのまま読む。置換文字列は空でもよい）"""
    rules = []
    if not os.path.exists(path):
        return rules
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if not line or line.startswith("#") or "\t" not in line:
                continue
            pat, rep = line.split("\t", 1)
            if not pat:
                continue
            try:
                rules.append((re.compile(pat), rep.replace("\\t", "\t")))
            except re.error as ex:
                print("normalize_ja.tsv の正規表現エラー: %s (%s)" % (pat, ex), file=sys.stderr)
    return rules


# ---------------------------------------------------------------- レポート
KATA_RE = re.compile(r"[ァ-ヺー・･]{3,}")


def kata_key(w):
    w = w.replace("・", "").replace("･", "").replace("ー", "")
    for a, b in (("ヴァ", "バ"), ("ヴィ", "ビ"), ("ヴェ", "ベ"), ("ヴォ", "ボ"), ("ヴ", "ブ"),
                 ("ティ", "テ"), ("ディ", "デ"), ("ウィ", "ウイ"), ("ウェ", "ウエ"), ("ッ", "")):
        w = w.replace(a, b)
    return w


def report(data, glossary_re, glossary_map, path):
    lines = []
    # 1) カタカナ語の揺れ
    groups = {}
    for r in data:
        for w in KATA_RE.findall(r.get("ja") or ""):
            groups.setdefault(kata_key(w), {}).setdefault(w, []).append(r["key"])
    var = [(k, v) for k, v in groups.items() if len(v) > 1]
    lines.append("■ カタカナ語の表記揺れ候補（%d 組）" % len(var))
    lines.append("   ※ normalize_ja.tsv に「揺れた表記<TAB>正しい表記」を追加すると一括統一できます")
    for _, v in sorted(var, key=lambda x: -sum(len(k) for k in x[1].values())):
        lines.append("  " + " / ".join("%s(%d件)" % (w, len(keys)) for w, keys in
                                       sorted(v.items(), key=lambda x: -len(x[1]))))
        for w, keys in v.items():
            lines.append("      %s: %s" % (w, ", ".join(keys[:5]) + (" …" if len(keys) > 5 else "")))
    # 2) 用語集の訳語が入っていない訳文（手修正などで崩れたもの）
    miss = []
    if glossary_re is not None:
        for r in data:
            ja = r.get("ja") or ""
            if not ja or r.get("manual"):
                continue
            plain = r["en"]
            for st, en_, _ in reversed(find_protected(plain)):
                plain = plain[:st] + " " * (en_ - st) + plain[en_:]
            for m in glossary_re.finditer(plain):
                want = glossary_map[m.group(0)]
                if want not in ja:
                    miss.append("  %s : 「%s」→「%s」がない : %s" % (r["key"], m.group(0), want, ja.replace("\n", " ")[:80]))
                    break
    lines.append("")
    lines.append("■ 用語集の訳語が使われていない訳文（%d 件）" % len(miss))
    lines += miss
    # 3) 未訳
    untr = [r for r in data if r["en"] and not r.get("ja")]
    lines.append("")
    lines.append("■ 未訳（%d 件）" % len(untr))
    lines += ["  %s : %s" % (r["key"], r["en"].replace("\n", " ")[:80]) for r in untr]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return len(var), len(miss), len(untr)


def save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def save_auto_glossary(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        f.write("# 自動用語集（固有名詞フェーズで生成）。直接編集してOK。\n")
        f.write("# 手動で確定させたい語は glossary_ja.tsv に書くと、こちらより優先されます。\n")
        for en, ja in sorted(rows.items()):
            f.write("%s\t%s\n" % (en, ja))


# ---------------------------------------------------------------- メイン
def main():
    ap = argparse.ArgumentParser(description="Ollama (PLaMo 2 Translate) で Sanitarium を日本語化")
    ap.add_argument("--src", default=os.path.join(ROOT, "work", "en_strings.json"))
    ap.add_argument("--out", default=os.path.join(ROOT, "translation", "translation_ja.json"))
    ap.add_argument("--glossary", default=os.path.join(ROOT, "translation", "glossary_ja.tsv"), help="手動用語集（最優先）")
    ap.add_argument("--auto-glossary", default=os.path.join(ROOT, "translation", "auto_glossary_ja.tsv"), help="自動用語集")
    ap.add_argument("--manual", default=os.path.join(ROOT, "translation", "manual_ja.json"), help="キーごとの手動訳（常に優先）")
    ap.add_argument("--normalize", default=os.path.join(ROOT, "translation", "normalize_ja.tsv"), help="後処理ルール")
    ap.add_argument("--report", default=os.path.join(ROOT, "translation", "consistency_report.txt"))
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--host", default=os.environ.get("OLLAMA_HOST", "http://localhost:11434"))
    ap.add_argument("--num-ctx", type=int, default=4096)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--only", default=None, help="このキー接頭辞の項目だけ処理（例: dialogue.）")
    ap.add_argument("--force", action="store_true", help="訳済み項目も再翻訳")
    ap.add_argument("--limit", type=int, default=0, help="処理する最大項目数（お試し用）")
    ap.add_argument("--names", action="store_true", help="固有名詞フェーズを行う（Sanitarium では既定で行わない）")
    ap.add_argument("--normalize-only", action="store_true", help="翻訳せず後処理とレポートだけ行う")
    args = ap.parse_args()
    if not args.host.startswith("http"):
        args.host = "http://" + args.host

    src = json.load(open(args.src, encoding="utf-8"))
    existing = {}
    if os.path.exists(args.out):
        for it in json.load(open(args.out, encoding="utf-8")):
            if it.get("ja"):
                existing[str(it["id"])] = it["ja"]
    manual = {}
    if os.path.exists(args.manual):
        manual = {k: v for k, v in json.load(open(args.manual, encoding="utf-8-sig")).items()
                  if not k.startswith("_") and v}

    data = []
    for it in src:
        r = {"id": it["id"], "key": it["key"], "en": it["en"], "ja": existing.get(str(it["id"]), "")}
        if not r["ja"] and r["en"] and not needs_translation(r["en"]):
            r["ja"] = r["en"]
        if r["key"] in manual:
            r["ja"] = manual[r["key"]]
            r["manual"] = True
        data.append(r)

    manual_gl = load_tsv(args.glossary)
    manual_gl_map = dict(manual_gl)
    auto_gl = dict(load_tsv(args.auto_glossary))
    rules = load_rules(args.normalize)

    def target(r):
        return (r["en"] and not r.get("manual") and (args.force or not r["ja"])
                and (args.only is None or r["key"].startswith(args.only)) and needs_translation(r["en"]))

    count = [0]

    def run_phase(name, rows, glossary_re, glossary_map, on_done=None):
        if args.limit:
            rows = rows[:max(0, args.limit - count[0])]
        if not rows:
            return []
        print("\n== %s: %d 件 ==" % (name, len(rows)))
        failed, t0 = [], time.time()
        for i, r in enumerate(rows, 1):
            ja = translate_one(args, r["en"], glossary_re, glossary_map)
            if ja is None:
                failed.append(r)
            else:
                r["ja"] = normalize(ja, rules)
                if on_done:
                    on_done(r)
            count[0] += 1
            if i % 10 == 0 or i == len(rows):
                save(args.out, data)
                el = time.time() - t0
                print("  [%d/%d] 失敗 %d / 経過 %ds / 残り約 %ds" % (i, len(rows), len(failed), el, el / i * (len(rows) - i)))
        return failed

    failed = []
    if not args.normalize_only:
        print("モデル: %s / 全 %d 項目 / 訳済み %d" % (args.model, len(data), sum(1 for r in data if r["ja"])))

        # フェーズ1: 固有名詞（名詞だけの短い項目）
        if args.names:
            names = [r for r in data if target(r) and NAME_KEY_RE.match(r["key"]) and len(r["en"]) <= 60
                     and not find_protected(r["en"])]
            # 名詞フェーズは手動用語集だけを使う（自分自身を置換しないため）
            mre, mmap = build_glossary(manual_gl, [])

            def add_auto(r):
                en = r["en"].strip()
                if len(en) >= 3 and en not in manual_gl_map:
                    auto_gl[en] = r["ja"].strip()
            failed += run_phase("固有名詞フェーズ", names, mre, mmap, add_auto)
            # 訳済みの名詞項目も自動用語集に反映
            for r in data:
                if (NAME_KEY_RE.match(r["key"]) and r.get("ja") and len(r["en"].strip()) >= 3 and len(r["en"]) <= 60
                        and not find_protected(r["en"]) and r["en"].strip() not in manual_gl_map
                        and r["en"].strip() not in auto_gl):
                    auto_gl[r["en"].strip()] = r["ja"].strip()
            save_auto_glossary(args.auto_glossary, auto_gl)

        # フェーズ2: 本文（用語集で名詞を固定）
        gre, gmap = build_glossary(manual_gl, list(auto_gl.items()))
        body = [r for r in data if target(r) and r not in failed]
        failed += run_phase("本文フェーズ", body, gre, gmap)
    else:
        gre, gmap = build_glossary(manual_gl, list(auto_gl.items()))

    # 後処理（全訳文）
    for r in data:
        if r.get("ja") and not r.get("manual") and needs_translation(r["en"]):
            r["ja"] = normalize(r["ja"], rules)
    save(args.out, data)

    v, m, u = report(data, gre, gmap, args.report)
    print("\n保存しました: %s" % args.out)
    print("表記揺れ候補 %d 組 / 用語不一致 %d 件 / 未訳 %d 件 → %s" % (v, m, u, args.report))
    if failed:
        p = os.path.splitext(args.out)[0] + "_failed.txt"
        with open(p, "w", encoding="utf-8") as f:
            for r in failed:
                f.write("%s\t%s\n" % (r["key"], r["en"].replace("\n", "\\n")))
        print("翻訳できなかった %d 件: %s（再実行で再挑戦、または translation_ja.json を手で修正）" % (len(failed), p))


if __name__ == "__main__":
    main()
