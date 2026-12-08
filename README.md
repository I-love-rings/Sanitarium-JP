# Sanitarium 日本語化パッチ（非公式）

PC 版「Sanitarium」（Amazon Games 版・GOG 版）の会話・説明文・メニュー・動画の字幕などを日本語で表示する非公式パッチと、その翻訳・ビルド用のツールです。

- ダウンロード: [Releases](../../releases/latest) の `Sanitarium_JP_Patch_v*.zip`
- 利用者向けの説明: [docs/README_dist.txt](docs/README_dist.txt)（配布 zip の README.txt）

## 使い方（要約）

1. zip を好きな場所にすべて展開する
2. ゲームを終了した状態で `SanitariumJP_Patch.exe` を実行し、「1」を入力して Enter（ゲームフォルダは自動で探す）
3. いつもどおりゲームを起動する

GOG 版では ScummVM 2026.4.0（公式配布の zip、約 118MB）をインストール中にダウンロードする（zip には含めない）。
元に戻すときは `アンインストール.bat`（または `SanitariumJP_Patch.exe` で「2」）。

このリポジトリにはゲームのデータや英語の原文は含めていません。配布するのは項目番号ごとの日本語と、
Amazon Games 版の exe への差分（日本語表示の処理）だけで、インストーラが利用者の PC のファイルから日本語版を組み立てます。

## しくみ

| 項目 | 内容 |
|---|---|
| 文章 | `RES.000`（Amazon Games 版は `Data\EN\RES.000`、GOG 版は `Data\RES.000`。中身は同じ）。項目番号ごとの文を GBK の日本語に置き換える |
| Amazon Games 版 | DotEmu 版の `Asylum_EN.exe`（32 ビット）。文字描画・幅計算・折り返しの関数の先頭を、新しいセクション `.jphook` に置いたフック（`hook/jp_hook.c`）へ飛ばす。字形は使う字だけを DotGothic16 16px で描いて exe に埋め込む |
| GOG 版 | 同梱の ScummVM 2.6.0 を公式の ScummVM 2026.4.0 に入れ替え、asylum エンジンの中国語版の判定（RES.000 の md5・サイズ）を日本語化した RES.000 のものに書き換える。中国語版の仕組みで GBK の文字を TTF で描くので、`NotoSansSC-Regular.otf` を DotGothic16 に差し替えた `fonts-cjk.dat` を extrapath に置く |
| 周りの声の字幕 | 英語版で字幕のない人物の声（RES.104 など）を文字起こしして訳し、RES.000 の空の項目と末尾に足す |
| 動画の字幕 | 英語版の字幕（RES.000 の項目）を訳す。字幕のない発話は文字起こしで探して足す |

## フォルダ構成

```
tools/
  extract_text.py        RES.000 から英語の文を取り出す（開発用）
  ollama_translate.py    下訳（ローカル LLM）と、用語集・正規化ルールの適用（開発用。英語の原文が必要）
  build_patch.py         訳文 → patch_data/sanitarium_ja.dat と hook/jp_glyphs.h（--res/--out で確認用の RES.000 も作る）
  exe_patch.py           hook/jp_hook.c をビルドして Asylum_EN.exe に組み込み、差分 patch_data/asylum_en_exe.patch を作る
  scummvm_patch.py       ScummVM の判定表の書き換え（開発用。インストーラと同じ処理）
  make_fontsdat.py       GOG 版用のフォント（DotGothic16-jp.ttf と fonts-cjk.dat）
  transcribe_*.py        動画・音声の文字起こし（faster-whisper）
  make_release.py        配布 zip を作る
hook/jp_hook.c           Amazon Games 版の日本語表示フック（clang で i686 向けにビルド）
installer/Installer.cs   配布用インストーラ（.NET Framework 4 の csc でビルド）
patch_data/              配布 zip に入れる訳文・exe の差分・フォント
translation/
  strings_ja.json        項目番号ごとの訳文（ビルドに使う最終の訳。build_patch.py が書き出す）
  manual_ja.json         手で直した訳（下訳より優先）
  ambient_ja.json        周りの声の字幕（サウンドの番号と訳文）
  glossary_ja.tsv        用語集
  normalize_ja.tsv       後処理の正規化ルール
fonts/                   DotGothic16 とそのライセンス
docs/                    配布用 README・リリースノート
```

## ビルド手順

下訳の `translation/translation_ja.json` は英語の原文を含むので公開していません。これが無いときは、
`build_patch.py` が `strings_ja.json` から訳文データを作ります（同じデータになります）。

```powershell
cd tools
python build_patch.py                                                # 訳文データと字形（--res/--out で確認用の RES.000 も作る）
python exe_patch.py build                                            # フック（clang が必要）
python exe_patch.py patch <元の Asylum_EN.exe> ../work/Asylum_EN_jp.exe
python make_fontsdat.py font ../patch_data/DotGothic16-jp.ttf
python make_release.py --version 1.0.0                               # 配布 zip
```

## ライセンス

- プログラムと訳文: MIT License（[LICENSE](LICENSE)）
- 日本語フォント: [DotGothic16](https://github.com/fontworks-fonts/DotGothic16)（SIL Open Font License 1.1、[fonts/DotGothic16_OFL.txt](fonts/DotGothic16_OFL.txt)）
- ScummVM（GPL v3）は含めない。GOG 版ではインストーラが公式配布の zip を使う
- ゲーム本体の著作権は各権利者に帰属します。このリポジトリにゲームのデータは含めていません
