Sanitarium 日本語化パッチ（非公式）
====================================

PC 版「Sanitarium」（Amazon Games 版・GOG 版）の会話・説明文・メニュー・動画の字幕などを日本語で表示する非公式パッチです。

■ 対応
  PC 版「Sanitarium」（Amazon Games 版・GOG 版）

■ 入れ方
  1. この zip を好きな場所にすべて展開します。
  2. ゲームを終了した状態で SanitariumJP_Patch.exe を実行し、「1」を入力して Enter を押します。
     ゲームフォルダは自動で探します（Amazon Games 版と GOG 版の両方があるときは番号で選びます）。
     見つからないときは、Asylum_EN.exe（Amazon Games 版）または sanitarium.ini（GOG 版）がある
     フォルダのパスを入力してください。
     「書き込めません」と出たときは、右クリックして「管理者として実行」してください。
  3. いつもどおりゲームを起動します。

■ GOG 版について
  GOG 版のゲームは、同梱の ScummVM 2.6.0 で動いています。日本語を表示するため、パッチは ScummVM を
  公式配布の ScummVM 2026.4.0（Windows 64bit 版）に入れ替えます。
  ScummVM はこの zip に入っていません。インストール中に「いまダウンロードしますか？」と聞かれたら
  「y」を入力すると、公式サイトから自動でダウンロードします（約 118MB）。
  手で用意するときは、次のファイルを保存して SanitariumJP_Patch.exe と同じフォルダに置いてください。
    https://downloads.scummvm.org/frs/scummvm/2026.4.0/scummvm-2026.4.0-win32-x86_64.zip
  ファイルが公式の配布物と一致するかは、インストーラが確かめます。

■ 元に戻し方
  アンインストール.bat を実行します（SanitariumJP_Patch.exe で「2」を選んでも同じです）。
  Amazon Games アプリの修復や、GOG GALAXY の「ファイルの確認／修復」でも元に戻ります。

■ 変更するファイル（元のファイルはゲームフォルダの _jp_backup に残します）
  Amazon Games 版
    Data\EN\RES.000   … 文章を日本語にする
    Asylum_EN.exe     … 日本語の文字を表示する処理を組み込む
    動画字幕と会話字幕の設定（%APPDATA%\DotEmu\Sanitarium\UserDefault.xml）をオンにします。
    この設定はアンインストールしてもオンのままです。
  GOG 版
    Data\RES.000         … 文章を日本語にする
    ScummVM\scummvm.exe  … ScummVM 2026.4.0 に入れ替え、日本語化した文章を判別できるようにする
    sanitarium.ini       … 日本語用の設定（字幕オンなど）を書き込む
    jp_fonts\            … 日本語フォントを置く（アンインストールで消えます）
  セーブデータには触れません。

■ 注意
  ・非公式のパッチです。開発元・販売元への問い合わせはしないでください。利用は自己責任でお願いします。
  ・ゲームの更新でファイルが置き換わったときは、もう一度インストールしてください。
  ・訳文は機械翻訳を下訳にして、全文を見直して手直ししています。
  ・画面の周りの人物の声のうち、英語版で字幕がなかったものにも日本語の字幕を足しています。

■ フォント
  ・日本語の文字: DotGothic16（Copyright 2020 The DotGothic16 Project Authors）
    https://github.com/fontworks-fonts/DotGothic16
    SIL Open Font License 1.1（fonts\DotGothic16_OFL.txt）
    GOG 版用の patch_data\DotGothic16-jp.ttf は、「·」（中黒）を全角の「・」の字形にしたものです。

■ ライセンス
  プログラムと訳文: MIT License（LICENSE.txt）
  ScummVM は GPL v3 のソフトウェアで、このパッチには含まれていません。
