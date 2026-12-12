"""Repeat the separation-quality test on REAL recorded audio.

The previous 2/6 result came from a song I synthesised, and Demucs was trained on
real recordings. If my synthetic timbre causes the mismatch, the finding would
not generalise. This runs the same measurement on the user's real accompaniment,
whose piano part is known from the original site's own transcription.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, ".")

ORIG = Path(r"..\lingpu-re\out\original_song_result.json")
SEP = Path(r"tests\_tmp\demucs_6s_real\htdemucs_6s\compare_song")
SR = 22050
BPM = 76.0
PPQ = 480

orig = json.loads(ORIG.read_text(encoding="utf-8"))
STEMS = ("piano", "guitar", "bass", "vocals", "other")

stems = {}
for s in STEMS:
    y, sr = sf.read(str(SEP / f"{s}.wav"), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    if sr != SR:
        import librosa
        y = librosa.resample(y, orig_sr=sr, target_sr=SR)
    stems[s] = y
print("stems:", {k: round(len(v)/SR, 1) for k, v in stems.items()})

# Resynthesise each original-site track from its own notes.
CFG = {
    "钢琴": ([(1, 1.0), (2, 0.42), (3, 0.22), (4, 0.11)], 2.6),
    "贝斯": ([(1, 1.0), (2, 0.35), (3, 0.12)], 1.2),
    "弦乐": ([(1, 1.0), (2, 0.40), (3, 0.24), (4, 0.14)], 0.6),
}
n_total = max(len(v) for v in stems.values())
track_audio = {}
for tr in orig["tracks"]:
    name = tr["instrument"]
    if name not in CFG:
        continue
    partials, decay = CFG[name]
    notes = json.loads(tr.get("notesJson") or "[]")
    buf = np.zeros(n_total, dtype=np.float64)
    for n in notes:
        f = 440.0 * 2 ** ((int(n["pitch"]) - 69) / 12)
        sec = n["startTick"] / PPQ * 60 / BPM
        dur = min(n["durationTicks"] / PPQ * 60 / BPM, 3.0)
        a = int(sec * SR)
        ln = min(int(dur * SR), n_total - a)
        if ln <= 0 or a < 0:
            continue
        t = np.arange(ln) / SR
        env = np.exp(-decay * t) * np.minimum(1.0, t / 0.01)
        v = np.zeros(ln)
        for h, amp in partials:
            if f * h < SR / 2:
                v += amp * np.sin(2 * np.pi * f * h * t)
        buf[a:a + ln] += env * v
    track_audio[name] = buf
print("resynthesised tracks:", {k: len(v) / SR for k, v in track_audio.items()})


def ncc(a, b):
    n = min(len(a), len(b))
    a = a[:n] - a[:n].mean()
    b = b[:n] - b[:n].mean()
    d = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / d) if d else 0.0


print()
print("correlation of each original-site track against each separated stem")
print(f"{'track':8s} " + " ".join(f"{s:>9s}" for s in STEMS) + "   best")
EXPECT = {"钢琴": "piano", "贝斯": "bass", "弦乐": "other"}
matrix = {}
ok = 0
for name, buf in track_audio.items():
    row = {s: ncc(buf, stems[s]) for s in STEMS}
    matrix[name] = row
    exp = EXPECT[name]
    best = max(row.items(), key=lambda kv: kv[1])
    hit = best[0] == exp
    ok += hit
    print(f"{name:8s} " + " ".join(f"{row[s]:9.4f}" for s in STEMS) +
          f"   {best[0]} {'OK' if hit else 'MISMATCH'}")

print()
print(f"REAL AUDIO result: {ok}/{len(track_audio)} tracks land on their expected stem")

out = Path(r"..\lingpu-re\out\separation_quality_real_audio.json")
out.write_text(json.dumps({
    "note": "Same test as separation_quality.json but on a real recording.",
    "source": str(SEP), "matrix": matrix, "expected": EXPECT,
    "matches": ok, "total": len(track_audio)}, ensure_ascii=False, indent=2),
    encoding="utf-8")
print("report:", out.resolve())