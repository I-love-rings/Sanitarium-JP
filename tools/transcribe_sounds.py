# リソースパック内の効果音・音声（RIFF WAV）を faster-whisper で文字起こしする（字幕のない声を探す用）。
# 使い方: <faster-whisper入りpython> transcribe_sounds.py <Dataフォルダ> <出力json> [パック名...]
import io, json, os, struct, sys
import av
import numpy as np
from faster_whisper import WhisperModel


def read_pack(path):
    d = open(path, "rb").read()
    n = struct.unpack_from("<I", d, 0)[0]
    offs = list(struct.unpack_from("<%dI" % n, d, 4))
    out = []
    for i in range(n):
        a = offs[i]
        b = offs[i + 1] if i + 1 < n else len(d)
        if a == 0 or b < a:
            b = a
        out.append(d[a:b])
    return out


def load_audio(data):
    c = av.open(io.BytesIO(data))
    rs = av.AudioResampler(format="s16", layout="mono", rate=16000)
    chunks = []
    for fr in c.decode(audio=0):
        for o in rs.resample(fr):
            chunks.append(o.to_ndarray().reshape(-1))
    for o in rs.resample(None):
        chunks.append(o.to_ndarray().reshape(-1))
    c.close()
    if not chunks:
        return np.zeros(0, np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0


data_dir, out = sys.argv[1], sys.argv[2]
packs = sys.argv[3:] or ["RES.%03d" % i for i in range(5, 19)] + ["RES.104", "RES.003"]
model = WhisperModel("medium.en", device="cpu", compute_type="int8")
res = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
for pk in packs:
    ents = read_pack(os.path.join(data_dir, pk))
    for i, x in enumerate(ents):
        key = "%s:%d" % (pk, i)
        if key in res or x[:4] != b"RIFF":
            continue
        try:
            a = load_audio(x)
        except Exception as e:
            res[key] = {"err": str(e)}
            continue
        dur = len(a) / 16000.0
        segs = []
        if dur >= 0.3:
            it, info = model.transcribe(a, language="en", vad_filter=os.environ.get("NOVAD") is None, beam_size=5,
                                        condition_on_previous_text=False)
            for s in it:
                segs.append({"s": round(s.start, 2), "e": round(s.end, 2), "t": s.text.strip(),
                             "nsp": round(s.no_speech_prob, 2), "lp": round(s.avg_logprob, 2)})
        res[key] = {"dur": round(dur, 2), "segs": segs}
        if len(res) % 50 == 0:
            json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False)
            print(key, len(res), flush=True)
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False)
    print("done", pk, flush=True)
