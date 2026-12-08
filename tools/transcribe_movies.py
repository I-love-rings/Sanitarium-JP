# 動画の英語音声を faster-whisper で文字起こしし、フレーム番号付きで保存する。
# 使い方: <faster-whisper入りpython> transcribe_movies.py <Vidsフォルダ> <出力json>
import json, os, sys
import av
from faster_whisper import WhisperModel

import numpy as np


def load_audio(path):
    c = av.open(path)
    rs = av.AudioResampler(format="s16", layout="mono", rate=16000)
    chunks = []
    for fr in c.decode(audio=0):
        for o in rs.resample(fr):
            chunks.append(o.to_ndarray().reshape(-1))
    for o in rs.resample(None):
        chunks.append(o.to_ndarray().reshape(-1))
    c.close()
    return np.concatenate(chunks).astype(np.float32) / 32768.0


vids, out = sys.argv[1], sys.argv[2]
model = WhisperModel("medium.en", device="cpu", compute_type="int8")
res = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
for fn in sorted(os.listdir(vids)):
    if not fn.lower().endswith((".ogv", ".smk")) or fn in res:
        continue
    path = os.path.join(vids, fn)
    c = av.open(path)
    vs = c.streams.video[0]
    fps = float(vs.average_rate or vs.guessed_rate or 15)
    nframes = vs.frames
    dur = float(c.duration / 1e6) if c.duration else None
    has_audio = bool(c.streams.audio)
    c.close()
    segs = []
    if has_audio:
        it, info = model.transcribe(load_audio(path), language="en", vad_filter=True, beam_size=5)
        for s in it:
            segs.append({"start": round(s.start, 2), "end": round(s.end, 2),
                         "f0": int(s.start * fps), "f1": int(s.end * fps), "text": s.text.strip()})
    res[fn] = {"fps": fps, "frames": nframes, "dur": dur, "audio": has_audio, "segs": segs}
    print(fn, fps, nframes, dur, len(segs), flush=True)
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
