"""Measure how well the separator actually isolates each instrument.

If stem S is supposed to hold instrument I, then audio reconstructed from I's
score notes should resemble stem S far more than other stems. That is measured
here by resynthesising each track alone and correlating it against every stem.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

sys.path.insert(0, ".")

GT = Path(r"tests\_tmp\ref_render\ground_truth.json")
SEP = Path(r"tests\_tmp\ref_render\pipeline_in\htdemucs_6s\reference_song")
gt = json.loads(GT.read_text(encoding="utf-8"))
BPM = float(gt["bpm"])
SR = 22050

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
print("stem lengths:", {k: round(len(v)/SR, 1) for k, v in stems.items()})

# Only pitched tracks; the drum track has no reliable pitch synthesis here.
CFG = {
    "钢琴": [(1, 1.0), (2, 0.42), (3, 0.22), (4, 0.11)],
    "木吉他": [(1, 1.0), (2, 0.30), (3, 0.12)],
    "电吉他清音": [(1, 1.0), (2, 0.25), (3, 0.10)],
    "贝斯": [(1, 1.0), (2, 0.35), (3, 0.12)],
    "弦乐": [(1, 1.0), (2, 0.40), (3, 0.24), (4, 0.14)],
    "人声": [(1, 1.0), (2, 0.55), (3, 0.30)],
}
DECAY = {"钢琴": 2.6, "木吉他": 2.0, "电吉他清音": 1.6,
         "贝斯": 1.2, "弦乐": 0.6, "人声": 1.0}

n_total = int(max(len(v) for v in stems.values()))
track_audio = {}
for name, ev in gt["tracks"].items():
    if name not in CFG:
        continue
    buf = np.zeros(n_total, dtype=np.float64)
    for e in ev:
        f = 440.0 * 2 ** ((int(e["pitch"]) - 69) / 12)
        a = int(e["sec"] * SR)
        n = min(int(min(e["dur"], 3.0) * SR), n_total - a)
        if n <= 0:
            continue
        t = np.arange(n) / SR
        env = np.exp(-DECAY[name] * t) * np.minimum(1.0, t / 0.01)
        v = np.zeros(n)
        for h, amp in CFG[name]:
            if f * h < SR / 2:
                v += amp * np.sin(2 * np.pi * f * h * t)
        buf[a:a + n] += env * v
    track_audio[name] = buf


def ncc(a, b):
    n = min(len(a), len(b))
    a = a[:n] - a[:n].mean()
    b = b[:n] - b[:n].mean()
    d = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / d) if d else 0.0


print()
print("correlation of each resynthesised track against each separated stem")
print(f"{'track':10s} " + " ".join(f"{s:>8s}" for s in STEMS) + "   best")
matrix = {}
for name, buf in track_audio.items():
    row = {s: ncc(buf, stems[s]) for s in STEMS}
    matrix[name] = row
    best = max(row.items(), key=lambda kv: kv[1])
    print(f"{name:10s} " + " ".join(f"{row[s]:8.4f}" for s in STEMS) +
          f"   {best[0]} ({best[1]:.4f})")

print()
print("interpretation: the diagonal cell (track X vs stem X) should be the largest")
EXPECT = {"钢琴": "piano", "木吉他": "guitar", "电吉他清音": "guitar",
          "贝斯": "bass", "弦乐": "other", "人声": "vocals"}
ok = 0
for name, row in matrix.items():
    exp = EXPECT[name]
    best = max(row.items(), key=lambda kv: kv[1])[0]
    hit = best == exp
    ok += hit
    print(f"  {name:10s} expected {exp:7s} got {best:7s} {'OK' if hit else 'MISMATCH'}")

out = Path(r"..\lingpu-re\out\separation_quality.json")
out.write_text(json.dumps({"matrix": matrix, "expected": EXPECT,
                           "matches": ok, "total": len(matrix)},
                          ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n{ok}/{len(matrix)} tracks land on their expected stem")
print("report:", out.resolve())