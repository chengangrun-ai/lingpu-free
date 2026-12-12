"""Sanity-check the separation measurement so it cannot be dismissed as an artefact.

Two independent checks that do not rely on resynthesis matching:
  1. If stems were well separated, their sum must reproduce the original mix.
  2. Each stem's spectral character should match its named instrument.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
import librosa

sys.path.insert(0, ".")

MIX = Path(r"tests\_tmp\ref_render\reference_song.wav")
SEP = Path(r"tests\_tmp\ref_render\pipeline_in\htdemucs_6s\reference_song")
SR = 22050

def load(p):
    y, sr = sf.read(str(p), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    if sr != SR:
        y = librosa.resample(y, orig_sr=sr, target_sr=SR)
    return y

mix = load(MIX)
stems = {s: load(SEP / f"{s}.wav") for s in
         ("piano", "guitar", "bass", "vocals", "other", "drums")}

n = min(len(mix), *(len(v) for v in stems.values()))
mix = mix[:n]
recon = np.sum([v[:n] for v in stems.values()], axis=0)

def ncc(a, b):
    a = a - a.mean(); b = b - b.mean()
    d = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / d) if d else 0.0

print("CHECK 1: do the six stems add back up to the original mix?")
print(f"  correlation(mix, sum(stems)) = {ncc(mix, recon):.4f}")
resid = mix - recon
print(f"  residual energy / mix energy  = {np.sum(resid**2)/np.sum(mix**2):.4f}")

print()
print("CHECK 2: does each stem's spectral profile fit its instrument name?")
print(f"{'stem':8s} {'rms':>10s} {'centroid Hz':>12s} {'flatness':>9s} {'low<200Hz':>10s} {'high>4kHz':>10s}")
prof = {}
for s, y in stems.items():
    seg = y[:min(len(y), SR * 60)]
    rms = float(np.sqrt(np.mean(seg ** 2)))
    cen = float(np.mean(librosa.feature.spectral_centroid(y=seg, sr=SR)))
    flat = float(np.mean(librosa.feature.spectral_flatness(y=seg)))
    spec = np.abs(np.fft.rfft(seg))
    freqs = np.fft.rfftfreq(len(seg), 1 / SR)
    tot = float(np.sum(spec ** 2)) + 1e-12
    low = float(np.sum(spec[freqs < 200] ** 2)) / tot
    high = float(np.sum(spec[freqs > 4000] ** 2)) / tot
    prof[s] = {"rms": rms, "centroid": cen, "flatness": flat,
               "low_ratio": low, "high_ratio": high}
    print(f"{s:8s} {rms:10.6f} {cen:12.1f} {flat:9.4f} {low:10.4f} {high:10.4f}")

print()
print("expected profile per instrument name:")
print("  bass   -> low centroid, high low-frequency share")
print("  vocals -> mid centroid, low flatness (tonal)")
print("  drums  -> high flatness (noise-like)")
print("  piano  -> low flatness, moderate centroid")
print("  guitar -> mid/high centroid")
print("  other  -> residual, mixed")
print()
b = prof["bass"]
print(f"bass low-frequency share {b['low_ratio']:.3f} and centroid {b['centroid']:.0f}Hz "
      f"-> {'consistent with a bass instrument' if b['low_ratio'] > 0.5 else 'NOT bass-like'}")
print(f"drums flatness {prof['drums']['flatness']:.3f} "
      f"-> {'consistent with percussion' if prof['drums']['flatness'] > 0.1 else 'NOT percussion-like'}")
print(f"piano flatness {prof['piano']['flatness']:.4f} "
      f"-> {'tonal, piano-like' if prof['piano']['flatness'] < 0.05 else 'noisy'}")
print(f"other carries {prof['other']['rms']:.6f} rms vs piano {prof['piano']['rms']:.6f}")

out = Path(r"..\lingpu-re\out\separation_checks.json")
out.write_text(json.dumps({"reconstruction_correlation": ncc(mix, recon),
                           "residual_energy_ratio": float(np.sum(resid**2)/np.sum(mix**2)),
                           "profiles": prof}, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nreport:", out.resolve())