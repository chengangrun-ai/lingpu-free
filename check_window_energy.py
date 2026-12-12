"""What is in the 153-190s window where the site found bass and drums?

Ours produces only 31 bass notes and 16 drum notes there against the site's 39 and
48. Check the separated stems' energy in that window: if the stems are nearly
empty there, the notes were never there to find.
"""
from __future__ import annotations
import json
from pathlib import Path

import numpy as np
import soundfile as sf

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")
SEP = Path(r"C:\Cami chan\dsh工作塔台\lingpu-free\tests\_tmp\demucs_6s_real\htdemucs_6s\compare_song")

print("stem energy by time window (RMS per 10s block, only 140-200s shown)")
print(f"{'stem':8s} " + " ".join(f"{s:>7d}-{s+10:<3d}" for s in range(140, 200, 10)))
data = {}
for name in ("vocals", "drums", "bass", "guitar", "piano", "other"):
    p = SEP / f"{name}.wav"
    if not p.is_file():
        continue
    y, sr = sf.read(str(p), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    row = []
    for start in range(140, 200, 10):
        a, b = int(start * sr), int(min(start + 10, len(y) / sr) * sr)
        if b <= a:
            row.append(0.0)
            continue
        row.append(float(np.sqrt(np.mean(y[a:b] ** 2))))
    data[name] = row
    print(f"{name:8s} " + " ".join(f"{v:10.5f}" for v in row))

print()
print("whole-file RMS for reference:")
for name in data:
    p = SEP / f"{name}.wav"
    y, sr = sf.read(str(p), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    print(f"  {name:8s} {float(np.sqrt(np.mean(y**2))):.6f}")

(OUT / "window_stem_energy.json").write_text(
    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("report:", OUT / "window_stem_energy.json")