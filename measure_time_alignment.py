"""Measure the true time offset between the original audio and the Demucs output.

If separation shifts the signal, every track's notes land at the wrong time and
all note-level comparisons are penalised for a fixable reason. This measures the
offset by cross-correlating the summed stems against the original song.
"""
from __future__ import annotations
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
import librosa
from scipy import signal

SONG = Path(r"tests\_tmp\compare_song.mp3")
STEMS = Path(r"tests\_tmp\demucs_6s_real\htdemucs_6s\compare_song")
SR = 22050


def load(path):
    y, sr = librosa.load(str(path), sr=SR, mono=True)
    return y


orig = load(SONG)
print(f"original: {len(orig)/SR:.2f}s")

parts = []
for name in ("vocals", "drums", "bass", "guitar", "piano", "other"):
    p = STEMS / f"{name}.wav"
    if p.is_file():
        parts.append(load(p))
        print(f"  {name}: {len(parts[-1])/SR:.2f}s")

mix = np.sum(parts, axis=0)
n = min(len(orig), len(mix))
a = orig[:n]
b = mix[:n]

# Normalise both so the correlation peak is meaningful.
a = (a - a.mean()) / (a.std() + 1e-12)
b = (b - b.mean()) / (b.std() + 1e-12)

max_lag = int(5.0 * SR)
corr = signal.correlate(a, b, mode="full", method="fft")
lags = signal.correlation_lags(len(a), len(b), mode="full")
mask = np.abs(lags) <= max_lag
sub_corr = corr[mask]
sub_lags = lags[mask]
best = int(np.argmax(sub_corr))
lag_samples = int(sub_lags[best])
denom = np.sqrt(np.sum(a ** 2) * np.sum(b ** 2))
peak = float(sub_corr[best] / denom)

print()
print(f"peak normalised correlation: {peak:.4f}")
print(f"best lag: {lag_samples} samples = {lag_samples/SR:+.4f} s")
print()
if abs(lag_samples) < int(0.01 * SR):
    print("VERDICT: separation is time-aligned with the original (offset < 10ms).")
else:
    print(f"VERDICT: separation is shifted by {lag_samples/SR:+.4f}s relative to the original.")

# Also report per-stem energy to confirm the mix is meaningful.
print()
print("energy shares:")
tot = sum(float(np.sum(p ** 2)) for p in parts) or 1.0
for name, p in zip(("vocals", "drums", "bass", "guitar", "piano", "other"), parts):
    print(f"  {name:7s} {100*float(np.sum(p**2))/tot:5.1f}%")
