# vids.cap の既存字幕と、文字起こし結果を突き合わせて一覧を出す（字幕のない発話を探す）。
import json, re, sys, os
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
VIDS_CAP = r"D:/Amazon Games/Library/Sanitarium/Data/EN/vids.cap"
# ScummVM engines/asylum/staticres.h video_subtitle_resourceIds
BASE = [-1, 1088, 1279, 1122, 1286, 1132, 1133, 1134, 1135, 1136,
        -1, -2, 1140, 1141, -2, -1, 1142, -1, -2, 1155,
        1157, 1159, 1162, 1164, -2, 1171, 1177, 1184, 1190, 1201,
        -2, -2, -2, 1207, 1213, 1217, 1223, 1227, -2, 1228,
        -2, 1244, 1247, 1250, 1256, 1120, 1127, -1, -1]


def read_cap():
    caps, cur = {}, None
    for line in open(VIDS_CAP, encoding="latin1"):
        m = re.match(r"\[MOV(\d+)\]", line.strip())
        if m:
            cur = int(m.group(1)); continue
        if line.strip().startswith("CAPTION") and cur is not None:
            nums = [int(x) for x in line.split("=", 1)[1].split()]
            caps[cur] = [tuple(nums[i:i + 3]) for i in range(0, len(nums) - 2, 3)]
    return caps


def main():
    en = {e["id"]: e["en"] for e in json.load(open(os.path.join(ROOT, "work/en_strings.json"), encoding="utf-8"))}
    tr = json.load(open(os.path.join(ROOT, "work/movie_transcripts.json"), encoding="utf-8"))
    caps = read_cap()
    out = []
    for fn in sorted(tr):
        m = re.match(r"MOV(\d+)", fn, re.I)
        mv = int(m.group(1))
        t = tr[fn]
        out.append("=== %s  (%.1fs, %s fps)  base=%s" % (fn, t["dur"] or 0, t["fps"], BASE[mv]))
        for f0, f1, idx in caps.get(mv, []):
            rid = BASE[mv] + idx
            out.append("  CAP %5d-%5d #%d (%d) %s" % (f0, f1, idx, rid, en.get(rid, "?").replace("\x01", "|")[:150]))
        for s in t["segs"]:
            out.append("  ASR %5d-%5d  %s" % (s["f0"], s["f1"], s["text"]))
    open(os.path.join(ROOT, "work/movie_caption_report.txt"), "w", encoding="utf-8").write("\n".join(out))


main()
