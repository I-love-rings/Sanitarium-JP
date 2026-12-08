// Sanitarium 日本語化パッチ インストーラ
// .NET Framework 4 の csc.exe でビルド（外部ライブラリ不要）。
//
// 対応: PC 版「Sanitarium」（Amazon Games 版・GOG 版）
//
// 共通: Data の RES.000（文章）に、patch_data\sanitarium_ja.dat の日本語（GBK）を組み込む。
//       英語の原文は配布物に含まず、利用者の RES.000 から組み立てる（tools/build_patch.py の apply_dat と同じ処理）。
// Amazon 版: Asylum_EN.exe に日本語表示フックを組み込む（patch_data\asylum_en_exe.patch の差分を当てる）。
// GOG 版: 同梱の ScummVM 2.6.0 を ScummVM 2026.4.0（公式配布の zip）に入れ替え、判定表の中国語版の項目の
//       RES.000 の md5・サイズを日本語化した RES.000 のものに書き換える（中国語版の仕組みで GBK を TTF で描く）。
//       DotGothic16 は jp_fonts\fonts-cjk.dat（ScummVM 内蔵の fonts-cjk.dat の "NotoSansSC-Regular.otf" を
//       差し替えたもの）で渡し、sanitarium.ini の
//       [asylum] に language=cn / extra=CD Patched / extrapath を書く。
// 書き換える前のファイルはゲームフォルダの _jp_backup に残し、アンインストールで元に戻す。
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Text;

static class Program
{
    const string TITLE = "Sanitarium 日本語化パッチ";
    const string BACKUP = "_jp_backup";
    const string RES_EN_SHA1 = "82e7e701b8c03368ff936119dffa91c79dbf4abc"; // 英語版 RES.000（Amazon・GOG 共通）
    const long RES_EN_SIZE = 272057;
    const string AMAZON_EXE = "Asylum_EN.exe";
    const string SVM_ZIP = "scummvm-2026.4.0-win32-x86_64.zip";
    const string SVM_URL = "https://downloads.scummvm.org/frs/scummvm/2026.4.0/scummvm-2026.4.0-win32-x86_64.zip";
    const string SVM_ZIP_SHA256 = "fb60cfc0828ed86ef24a60c04b9390676493ab85892d81c56d1de90367d56736";
    const string ZH_MD5 = "4e279f32d2a0e4099f3e174aa6dcf1e8";
    const long ZH_SIZE = 208458;

    enum Edition { Amazon, Gog }

    static int Main(string[] args)
    {
        Console.OutputEncoding = Encoding.UTF8;
        Console.WriteLine(TITLE);
        Console.WriteLine(new string('-', 60));
        bool uninstall = args.Any(a => a == "/u" || a == "-u" || a == "--uninstall");
        bool quiet = args.Any(a => a == "/q" || a == "-q");
        string gameArg = args.FirstOrDefault(a => !a.StartsWith("/") && !a.StartsWith("-"));
        try
        {
            string game = FindGame(gameArg, quiet);
            if (game == null) { Pause(quiet); return 1; }
            Edition ed = Detect(game).Value;
            Console.WriteLine("ゲームフォルダ: " + game);
            Console.WriteLine("版: " + (ed == Edition.Amazon ? "Amazon Games 版" : "GOG 版"));
            if (!uninstall && !quiet)
            {
                Console.WriteLine();
                Console.WriteLine("  1) 日本語化する（再インストールも同じ）");
                Console.WriteLine("  2) 元に戻す（アンインストール）");
                Console.Write("番号を入力して Enter: ");
                string s = (Console.ReadLine() ?? "").Trim();
                if (s == "2") uninstall = true;
                else if (s != "1") { Console.WriteLine("中止しました。"); Pause(quiet); return 1; }
            }
            if (GameRunning(game))
                throw new Exception("ゲームが起動中です。終了してから実行してください。");
            if (uninstall)
                Console.WriteLine(Uninstall(game) ? "元に戻しました。" : "日本語化は適用されていません。");
            else
            {
                Install(game, ed, quiet);
                Console.WriteLine();
                Console.WriteLine("日本語化が完了しました。いつもどおりゲームを起動してください。");
            }
            Pause(quiet);
            return 0;
        }
        catch (UnauthorizedAccessException)
        {
            Console.WriteLine();
            Console.WriteLine("エラー: ゲームフォルダに書き込めません。");
            Console.WriteLine("SanitariumJP_Patch.exe を右クリックして「管理者として実行」してください。");
            Pause(quiet);
            return 1;
        }
        catch (Exception ex)
        {
            Console.WriteLine();
            Console.WriteLine("エラー: " + ex.Message);
            Pause(quiet);
            return 1;
        }
    }

    static void Pause(bool quiet)
    {
        if (quiet) return;
        Console.WriteLine();
        Console.Write("Enter キーで終了します...");
        Console.ReadLine();
    }

    static string HereDir() { return AppDomain.CurrentDomain.BaseDirectory; }
    static string PatchData(string name) { return Path.Combine(HereDir(), "patch_data", name); }

    // ------------------------------------------------------------ ゲームフォルダ
    static Edition? Detect(string dir)
    {
        if (string.IsNullOrEmpty(dir) || !Directory.Exists(dir)) return null;
        if (File.Exists(Path.Combine(dir, AMAZON_EXE)) && File.Exists(Path.Combine(dir, "Data", "EN", "RES.000")))
            return Edition.Amazon;
        if (File.Exists(Path.Combine(dir, "ScummVM", "scummvm.exe")) && File.Exists(Path.Combine(dir, "Data", "RES.000"))
            && File.Exists(Path.Combine(dir, "sanitarium.ini")))
            return Edition.Gog;
        return null;
    }

    static string FindGame(string arg, bool quiet)
    {
        if (arg != null)
        {
            if (Detect(arg) != null) return Path.GetFullPath(arg);
            Console.WriteLine("指定したフォルダに Sanitarium（Amazon Games 版・GOG 版）が見つかりません: " + arg);
            return null;
        }
        var cands = new List<string>();
        string here = HereDir().TrimEnd('\\');
        cands.Add(here);
        cands.Add(Path.GetDirectoryName(here));
        string gogReg = null;
        try
        {
            using (var k = Microsoft.Win32.Registry.LocalMachine.OpenSubKey(@"SOFTWARE\WOW6432Node\GOG.com\Games\1207658811"))
                if (k != null) gogReg = k.GetValue("path") as string;
        }
        catch { }
        if (gogReg != null) cands.Add(gogReg);
        foreach (var drv in DriveInfo.GetDrives())
        {
            if (drv.DriveType != DriveType.Fixed) continue;
            string r = drv.RootDirectory.FullName;
            cands.Add(Path.Combine(r, "Amazon Games", "Library", "Sanitarium"));
            cands.Add(Path.Combine(r, "GOG Galaxy", "Games", "Sanitarium"));
            cands.Add(Path.Combine(r, "GOG Games", "Sanitarium"));
            cands.Add(Path.Combine(r, "Program Files (x86)", "GOG Galaxy", "Games", "Sanitarium"));
            cands.Add(Path.Combine(r, "Program Files", "GOG Galaxy", "Games", "Sanitarium"));
        }
        var found = new List<string>();
        foreach (var c in cands)
        {
            if (c == null) continue;
            try
            {
                string full = Path.GetFullPath(c).TrimEnd('\\');
                if (Detect(full) != null && !found.Any(f => string.Equals(f, full, StringComparison.OrdinalIgnoreCase)))
                    found.Add(full);
            }
            catch { }
        }
        if (found.Count == 1) return found[0];
        if (found.Count > 1 && !quiet)
        {
            Console.WriteLine("Sanitarium が複数見つかりました:");
            for (int i = 0; i < found.Count; i++)
                Console.WriteLine("  {0}) {1}（{2}）", i + 1, found[i], Detect(found[i]) == Edition.Amazon ? "Amazon Games 版" : "GOG 版");
            Console.Write("番号を入力して Enter: ");
            int n;
            if (int.TryParse((Console.ReadLine() ?? "").Trim(), out n) && n >= 1 && n <= found.Count) return found[n - 1];
            Console.WriteLine("中止しました。");
            return null;
        }
        if (found.Count > 1) return found[0];
        if (!quiet)
        {
            Console.WriteLine("Sanitarium のフォルダが見つかりませんでした。");
            Console.Write("ゲームのフォルダ（Asylum_EN.exe または sanitarium.ini があるフォルダ）を入力して Enter: ");
            string s = (Console.ReadLine() ?? "").Trim().Trim('"');
            if (Detect(s) != null) return Path.GetFullPath(s);
        }
        Console.WriteLine("Sanitarium（Amazon Games 版・GOG 版）が見つかりません。");
        return null;
    }

    static bool GameRunning(string game)
    {
        foreach (var name in new[] { "Asylum_EN", "Asylum_DE", "Asylum_FR", "scummvm" })
            foreach (var p in Process.GetProcessesByName(name))
            {
                try
                {
                    string f = p.MainModule.FileName;
                    if (f.StartsWith(game, StringComparison.OrdinalIgnoreCase)) return true;
                }
                catch { }
            }
        return false;
    }

    // ------------------------------------------------------------ 共通処理
    static string Hex(byte[] h) { return string.Concat(h.Select(b => b.ToString("x2"))); }
    static string Sha1(byte[] d) { using (var s = SHA1.Create()) return Hex(s.ComputeHash(d)); }
    static string Sha256(byte[] d) { using (var s = SHA256.Create()) return Hex(s.ComputeHash(d)); }
    static string Md5(byte[] d) { using (var s = MD5.Create()) return Hex(s.ComputeHash(d)); }

    // 元のファイルを _jp_backup に残す（すでにあれば残っている方を正とする）
    static string BackupPath(string game, string rel) { return Path.Combine(game, BACKUP, rel); }

    static byte[] Original(string game, string rel)
    {
        string bk = BackupPath(game, rel);
        if (File.Exists(bk)) return File.ReadAllBytes(bk);
        byte[] d = File.ReadAllBytes(Path.Combine(game, rel));
        return d;
    }

    static void SaveBackup(string game, string rel)
    {
        string bk = BackupPath(game, rel);
        if (File.Exists(bk)) return;
        Directory.CreateDirectory(Path.GetDirectoryName(bk));
        File.Copy(Path.Combine(game, rel), bk);
    }

    static byte[] BuildRes(byte[] res, byte[] dat)
    {
        if (Encoding.ASCII.GetString(dat, 0, 8) != "SANJA001") throw new Exception("patch_data の形式が違います。");
        uint nEntries = BitConverter.ToUInt32(dat, 8), n = BitConverter.ToUInt32(dat, 12);
        var rep = new Dictionary<int, byte[]>();
        int o = 16;
        for (int k = 0; k < n; k++)
        {
            int id = BitConverter.ToUInt16(dat, o), len = BitConverter.ToUInt16(dat, o + 2);
            var b = new byte[len];
            Buffer.BlockCopy(dat, o + 4, b, 0, len);
            rep[id] = b;
            o += 4 + len;
        }
        int cnt0 = (int)BitConverter.ToUInt32(res, 0);
        if (cnt0 != nEntries) throw new Exception("RES.000 の項目数が想定と違います。");
        var offs = new long[cnt0 + 1];
        for (int i = 0; i < cnt0; i++) offs[i] = BitConverter.ToUInt32(res, 4 + 4 * i);
        offs[cnt0] = res.Length;
        int cnt = cnt0;
        foreach (int id in rep.Keys) if (id + 1 > cnt) cnt = id + 1; // 追加の項目（周りの声の字幕）は末尾に足す
        var entries = new List<byte[]>();
        for (int i = 0; i < cnt; i++)
        {
            byte[] e;
            if (!rep.TryGetValue(i, out e))
            {
                if (i < cnt0)
                {
                    e = new byte[offs[i + 1] - offs[i]];
                    Buffer.BlockCopy(res, (int)offs[i], e, 0, e.Length);
                }
                else e = new byte[] { 0 };
            }
            entries.Add(e);
        }
        using (var ms = new MemoryStream())
        using (var w = new BinaryWriter(ms))
        {
            w.Write((uint)cnt);
            uint pos = (uint)(4 + 4 * cnt);
            foreach (var e in entries) { w.Write(pos); pos += (uint)e.Length; }
            foreach (var e in entries) w.Write(e);
            return ms.ToArray();
        }
    }

    static byte[] InstallRes(string game, string rel)
    {
        byte[] orig = Original(game, rel);
        if (orig.Length != RES_EN_SIZE || Sha1(orig) != RES_EN_SHA1)
            throw new Exception(rel + " が英語版の元のファイルではありません。\n"
                + "Amazon Games アプリや GOG GALAXY の「修復／ファイルの確認」でゲームを元に戻してから、もう一度実行してください。");
        SaveBackup(game, rel);
        byte[] res = BuildRes(orig, File.ReadAllBytes(PatchData("sanitarium_ja.dat")));
        File.WriteAllBytes(Path.Combine(game, rel), res);
        Console.WriteLine("  文章（" + rel + "）を日本語にしました。");
        return res;
    }

    static void Install(string game, Edition ed, bool quiet)
    {
        if (ed == Edition.Amazon)
        {
            InstallRes(game, Path.Combine("Data", "EN", "RES.000"));
            PatchAmazonExe(game);
            EnableAmazonSubtitles();
        }
        else
        {
            byte[] zip = GetScummVMZip(quiet); // 先に用意する（無いときに文章だけ書き換わった状態で止まらないように）
            byte[] res = InstallRes(game, Path.Combine("Data", "RES.000"));
            InstallScummVM(game, res, zip);
        }
        File.WriteAllText(Path.Combine(game, BACKUP, "installed.txt"),
            TITLE + "\r\n" + (ed == Edition.Amazon ? "Amazon" : "GOG") + "\r\n" + DateTime.Now.ToString("s") + "\r\n", Encoding.UTF8);
    }

    // ------------------------------------------------------------ Amazon 版
    static void PatchAmazonExe(string game)
    {
        byte[] orig = Original(game, AMAZON_EXE);
        byte[] diff = File.ReadAllBytes(PatchData("asylum_en_exe.patch"));
        if (Encoding.ASCII.GetString(diff, 0, 8) != "SANEXE01") throw new Exception("patch_data の形式が違います。");
        uint osize = BitConverter.ToUInt32(diff, 8);
        string osha = Hex(diff.Skip(12).Take(20).ToArray());
        uint nsize = BitConverter.ToUInt32(diff, 32);
        string nsha = Hex(diff.Skip(36).Take(20).ToArray());
        if (orig.Length != osize || Sha1(orig) != osha)
            throw new Exception(AMAZON_EXE + " が想定の版（Amazon Games 版）ではありません。\n"
                + "Amazon Games アプリの修復でゲームを元に戻してから、もう一度実行してください。");
        SaveBackup(game, AMAZON_EXE);
        var d = new byte[nsize];
        Buffer.BlockCopy(orig, 0, d, 0, (int)Math.Min(orig.Length, nsize));
        uint n = BitConverter.ToUInt32(diff, 56);
        int o = 60;
        for (int k = 0; k < n; k++)
        {
            int off = (int)BitConverter.ToUInt32(diff, o), len = (int)BitConverter.ToUInt32(diff, o + 4);
            Buffer.BlockCopy(diff, o + 8, d, off, len);
            o += 8 + len;
        }
        if (Sha1(d) != nsha) throw new Exception("exe の組み立てに失敗しました。");
        File.WriteAllBytes(Path.Combine(game, AMAZON_EXE), d);
        Console.WriteLine("  " + AMAZON_EXE + " に日本語表示を組み込みました。");
    }

    // 動画字幕・会話字幕（Movie_Subtitles / Interaction_Subtitles）をオンにする。
    // 設定ファイルがまだ無い場合は、パッチ済み exe の既定値（オン）が使われる。
    static void EnableAmazonSubtitles()
    {
        string xml = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "DotEmu", "Sanitarium", "UserDefault.xml");
        if (!File.Exists(xml)) return;
        string s = File.ReadAllText(xml);
        string t = s.Replace("<Movie_Subtitles>0</Movie_Subtitles>", "<Movie_Subtitles>1</Movie_Subtitles>")
                    .Replace("<Interaction_Subtitles>0</Interaction_Subtitles>", "<Interaction_Subtitles>1</Interaction_Subtitles>");
        if (t != s)
        {
            File.WriteAllText(xml, t, new UTF8Encoding(false));
            Console.WriteLine("  ゲーム設定で動画字幕・会話字幕をオンにしました。");
        }
    }

    // ------------------------------------------------------------ GOG 版
    static byte[] GetScummVMZip(bool quiet)
    {
        foreach (var dir in new[] { HereDir(), Path.Combine(HereDir(), "patch_data") })
        {
            string p = Path.Combine(dir, SVM_ZIP);
            if (File.Exists(p))
            {
                byte[] z = File.ReadAllBytes(p);
                if (Sha256(z) == SVM_ZIP_SHA256) return z;
                Console.WriteLine("  " + p + " は公式の配布ファイルと一致しないので使いません。");
            }
        }
        Console.WriteLine();
        Console.WriteLine("GOG 版では、ScummVM 2026.4.0（公式の Windows 64bit 版、約 118MB）が必要です。");
        Console.WriteLine("  " + SVM_URL);
        if (quiet) throw new Exception(SVM_ZIP + " をパッチのフォルダに置いてから実行してください。");
        Console.Write("いまダウンロードしますか？ (y/n): ");
        string s = (Console.ReadLine() ?? "").Trim().ToLowerInvariant();
        if (s != "y" && s != "yes")
            throw new Exception("中止しました。上の URL から " + SVM_ZIP + " を手で保存し、SanitariumJP_Patch.exe と同じフォルダに置いてから、もう一度実行してください。");
        ServicePointManager.SecurityProtocol = (SecurityProtocolType)3072; // TLS 1.2
        Console.WriteLine("  ダウンロード中...");
        byte[] zip;
        using (var wc = new WebClient()) zip = wc.DownloadData(SVM_URL);
        if (Sha256(zip) != SVM_ZIP_SHA256) throw new Exception("ダウンロードしたファイルが公式の配布ファイルと一致しません。");
        try { File.WriteAllBytes(Path.Combine(HereDir(), SVM_ZIP), zip); } catch { }
        return zip;
    }

    static byte[] ExtractScummVMExe(byte[] zip)
    {
        using (var ms = new MemoryStream(zip))
        using (var za = new ZipArchive(ms, ZipArchiveMode.Read))
        {
            var e = za.Entries.FirstOrDefault(x => x.FullName.EndsWith("/scummvm.exe", StringComparison.OrdinalIgnoreCase));
            if (e == null) throw new Exception("zip の中に scummvm.exe がありません。");
            using (var s = e.Open())
            using (var o = new MemoryStream())
            {
                s.CopyTo(o);
                return o.ToArray();
            }
        }
    }

    static int Find(byte[] d, byte[] pat, int start)
    {
        for (int i = start; i <= d.Length - pat.Length; i++)
        {
            if (d[i] != pat[0]) continue;
            int k = 1;
            while (k < pat.Length && d[i + k] == pat[k]) k++;
            if (k == pat.Length) return i;
        }
        return -1;
    }

    // scummvm_patch.py と同じ処理
    static void PatchScummVM(byte[] d, byte[] res)
    {
        byte[] zh = Encoding.ASCII.GetBytes(ZH_MD5);
        int i = Find(d, zh, 0);
        if (i < 0 || Find(d, zh, i + 1) >= 0) throw new Exception("ScummVM の判定表が見つかりません。");
        Buffer.BlockCopy(Encoding.ASCII.GetBytes(Md5(res)), 0, d, i, 32);
        int e = BitConverter.ToInt32(d, 0x3C);
        int nsec = BitConverter.ToUInt16(d, e + 6), optsz = BitConverter.ToUInt16(d, e + 20);
        long imgbase = BitConverter.ToInt64(d, e + 24 + 24);
        int st = e + 24 + optsz;
        long va = -1;
        for (int k = 0; k < nsec; k++)
        {
            uint sva = BitConverter.ToUInt32(d, st + 40 * k + 12), rs = BitConverter.ToUInt32(d, st + 40 * k + 16), rp = BitConverter.ToUInt32(d, st + 40 * k + 20);
            if (i >= rp && i < rp + rs) va = imgbase + sva + (i - rp);
        }
        byte[] ptr = BitConverter.GetBytes(va), size = BitConverter.GetBytes(ZH_SIZE);
        int n = 0, j = -1;
        while ((j = Find(d, ptr, j + 1)) >= 0)
        {
            bool m = true;
            for (int k = 0; k < 8; k++) if (d[j + 8 + k] != size[k]) { m = false; break; }
            if (!m) continue;
            Buffer.BlockCopy(BitConverter.GetBytes((long)res.Length), 0, d, j + 8, 8);
            n++;
        }
        if (n != 2) throw new Exception("ScummVM の判定表の書き換えに失敗しました。");
    }

    // scummvm.exe に内蔵の fonts-cjk.dat を取り出し、NotoSansSC-Regular.otf だけ DotGothic16 に差し替える
    // （tools/make_fontsdat.py の cjk と同じ処理）。asylum エンジンは中国語版のときこの名前のフォントを使う。
    const string CJK_TARGET = "NotoSansSC-Regular.otf";
    static byte[] MakeCjkFonts(byte[] exe, byte[] font)
    {
        byte[] name = Encoding.ASCII.GetBytes(CJK_TARGET), cdsig = { 0x50, 0x4B, 1, 2 }, eocd = { 0x50, 0x4B, 5, 6 };
        int i = Find(exe, cdsig, 0);
        while (i >= 0)
        {
            int ln = BitConverter.ToUInt16(exe, i + 28);
            if (ln == name.Length && Find(exe, name, i + 46) == i + 46) break;
            i = Find(exe, cdsig, i + 4);
        }
        if (i < 0) throw new Exception("ScummVM の fonts-cjk.dat が見つかりません。");
        int e = Find(exe, eocd, i);
        int cdSize = BitConverter.ToInt32(exe, e + 12), cdOff = BitConverter.ToInt32(exe, e + 16);
        int clen = BitConverter.ToUInt16(exe, e + 20);
        int start = e - cdSize - cdOff, end = e + 22 + clen;
        using (var src = new ZipArchive(new MemoryStream(exe, start, end - start), ZipArchiveMode.Read))
        using (var ms = new MemoryStream())
        {
            using (var dst = new ZipArchive(ms, ZipArchiveMode.Create, true))
            {
                foreach (var en in src.Entries)
                {
                    if (en.FullName == CJK_TARGET) continue;
                    var ne = dst.CreateEntry(en.FullName, CompressionLevel.Optimal);
                    using (var a = en.Open()) using (var b = ne.Open()) a.CopyTo(b);
                }
                var fe = dst.CreateEntry(CJK_TARGET, CompressionLevel.Optimal);
                using (var b = fe.Open()) b.Write(font, 0, font.Length);
            }
            return ms.ToArray();
        }
    }

    static void InstallScummVM(string game, byte[] res, byte[] zip)
    {
        string exeRel = Path.Combine("ScummVM", "scummvm.exe");
        byte[] exe = ExtractScummVMExe(zip);
        PatchScummVM(exe, res);
        SaveBackup(game, exeRel);
        File.WriteAllBytes(Path.Combine(game, exeRel), exe);
        Console.WriteLine("  ScummVM を 2026.4.0 に入れ替えました（日本語の判定を追加）。");

        string fontDir = Path.Combine(game, "jp_fonts");
        Directory.CreateDirectory(fontDir);
        File.WriteAllBytes(Path.Combine(fontDir, "fonts-cjk.dat"), MakeCjkFonts(exe, File.ReadAllBytes(PatchData("DotGothic16-jp.ttf"))));
        File.Copy(Path.Combine(HereDir(), "fonts", "DotGothic16_OFL.txt"), Path.Combine(fontDir, "DotGothic16_OFL.txt"), true);
        Console.WriteLine("  DotGothic16 を jp_fonts に置きました。");

        SaveBackup(game, "sanitarium.ini");
        string iniPath = Path.Combine(game, "sanitarium.ini");
        var lines = File.ReadAllLines(Path.Combine(game, BACKUP, "sanitarium.ini")).ToList();
        var set = new Dictionary<string, string> {
            { "language", "cn" }, { "extra", "CD Patched" }, { "extrapath", fontDir + "\\" },
            { "guioptions", "" }, { "description", "Sanitarium (日本語化)" },
            { "subtitles", "true" }, { "show_encounter_subtitles", "true" } };
        var outLines = new List<string>();
        bool inAsylum = false;
        var done = new HashSet<string>();
        foreach (var raw in lines)
        {
            string l = raw.Trim();
            if (l.StartsWith("["))
            {
                if (inAsylum) foreach (var kv in set) if (!done.Contains(kv.Key) && kv.Value != "") outLines.Add(kv.Key + "=" + kv.Value);
                inAsylum = l.Equals("[asylum]", StringComparison.OrdinalIgnoreCase);
                outLines.Add(raw);
                continue;
            }
            int eq = l.IndexOf('=');
            if (inAsylum && eq > 0)
            {
                string key = l.Substring(0, eq).Trim();
                if (set.ContainsKey(key))
                {
                    if (set[key] != "") outLines.Add(key + "=" + set[key]);
                    done.Add(key);
                    continue;
                }
            }
            outLines.Add(raw);
        }
        if (inAsylum) foreach (var kv in set) if (!done.Contains(kv.Key) && kv.Value != "") outLines.Add(kv.Key + "=" + kv.Value);
        File.WriteAllLines(iniPath, outLines, new UTF8Encoding(false));
        Console.WriteLine("  sanitarium.ini を日本語用に設定しました。");
    }

    // ------------------------------------------------------------ アンインストール
    static bool Uninstall(string game)
    {
        string bk = Path.Combine(game, BACKUP);
        if (!Directory.Exists(bk)) return false;
        foreach (var f in Directory.GetFiles(bk, "*", SearchOption.AllDirectories))
        {
            string rel = f.Substring(bk.Length + 1);
            if (rel == "installed.txt") continue;
            File.Copy(f, Path.Combine(game, rel), true);
            Console.WriteLine("  元に戻しました: " + rel);
        }
        string fontDir = Path.Combine(game, "jp_fonts");
        if (Directory.Exists(fontDir)) Directory.Delete(fontDir, true);
        Directory.Delete(bk, true);
        return true;
    }
}
