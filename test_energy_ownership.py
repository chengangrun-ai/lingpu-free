"""Test whether stem energy can assign notes to the right track.

The earlier ownership test scored each rule by asking whether it picked the
ground-truth stem for duplicated notes only, and used a weak pitch-prior as the
best rule. This version measures the decisive question directly: for every truth
note, which stem's audio actually carries the most energy at that pitch and time,
and how often is that the correct track?
"""
from __future__ import annotations
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, ".")

GT = Path(r"tests\_tmp\ref_render\ground_truth.json")
SEP = Path(r"tests\_tmp\ref_render\pipeline_in\htdemucs_6s\reference_song")
gt = json.loads(GT.read_text(encoding="utf-8"))
BPM = float(gt["bpm"])

STEM_MAP = {"钢琴": "piano", "木吉他": "guitar", "电吉他清音": "guitar",
            "贝斯": "bass", "鼓": "drums", "弦乐": "other", "人声": "vocals"}
STEMS = ("piano", "guitar", "bass", "vocals", "other")

audio = {}
for s in STEMS:
    y, sr = sf.read(str(SEP / f"{s}.wav"), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    audio[s] = (y, sr)
print("loaded stems:", {k: len(v[0]) / v[1] for k, v in audio.items()})


def band_energy(src, pitch, sec, win=0.08):
    """Sum of squared magnitude in the note's own band around its onset."""
    y, sr = audio[src]
    center = int(sec * sr)
    half = int(win * sr)
    a = max(0, center - half)
    b = min(len(y), center + half)
    if b - a < 256:
        return 0.0
    seg = y[a:b] * np.hanning(b - a)
    spec = np.abs(np.fft.rfft(seg))
    freqs = np.fft.rfftfreq(len(seg), 1 / sr)
    f0 = 440.0 * 2 ** ((pitch - 69) / 12)
    lo, hi = f0 * 0.94, f0 * 1.06
    band = (freqs >= lo) & (freqs <= hi)
    if not band.any():
        return 0.0
    return float(np.sum(spec[band] ** 2))


# For each truth note, which stem has the most energy in that note's band?
rows = []
for name, ev in gt["tracks"].items():
    src = STEM_MAP.get(name)
    if not src or name == "鼓":
        continue
    for e in ev:
        p, sec = int(e["pitch"]), float(e["sec"])
        energies = {s: band_energy(s, p, sec) for s in STEMS}
        best = max(energies.items(), key=lambda kv: kv[1])[0]
        tot = sum(energies.values()) or 1e-12
        rows.append({"track": name, "expected": src, "picked": best,
                     "confident": energies[best] / tot})

print(f"\ntruth notes evaluated: {len(rows)}")
correct = sum(1 for r in rows if r["picked"] == r["expected"])
print(f"energy picks the correct stem: {correct}/{len(rows)} = {correct/len(rows):.3f}")

print()
print(f"{'truth track':10s} {'expected':9s} {'correct':>8s} {'total':>7s} {'acc':>6s}  most-picked")
per = defaultdict(lambda: [0, 0, defaultdict(int)])
for r in rows:
    e = per[r["track"]]
    e[1] += 1
    if r["picked"] == r["expected"]:
        e[0] += 1
    e[2][r["picked"]] += 1
for track, (ok, tot, picks) in per.items():
    top = ", ".join(f"{k}:{v}" for k, v in sorted(picks.items(), key=lambda kv: -kv[1])[:3])
    print(f"{track:10s} {'':9s} {ok:8d} {tot:7d} {ok/tot:6.3f}  {top}")

# How confident are the picks? A useful rule should be right when confident.
print()
for th in (0.4, 0.5, 0.6, 0.7, 0.8):
    sub = [r for r in rows if r["confident"] >= th]
    if not sub:
        continue
    acc = sum(1 for r in sub if r["picked"] == r["expected"]) / len(sub)
    print(f"confidence >= {th:.1f}: n={len(sub):5d} accuracy={acc:.3f}")

out = Path(r"..\lingpu-re\out\stem_energy_ownership.json")
out.write_text(json.dumps({
    "note": "Does per-stem band energy identify which track a note belongs to?",
    "evaluated": len(rows), "correct": correct, "accuracy": correct / len(rows),
    "per_track": {k: {"correct": v[0], "total": v[1]} for k, v in per.items()},
}, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nreport:", out.resolve())