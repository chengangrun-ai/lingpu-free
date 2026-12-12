"""Check whether the synthetic-song mismatch is caused by my synthesis choices.

The 2/6 result comes from audio I synthesised. If it is an artefact of additive
synthesis (pure sines, no noise, no room), it says nothing about real music. This
tests the separator on audio whose ground truth is known by construction, using
several different timbres including noise-rich ones.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, ".")

SR = 44100
OUT = Path(r"tests\_tmp\timbre_test")
OUT.mkdir(parents=True, exist_ok=True)
STEMS = ("piano", "guitar", "bass", "vocals", "other")

# Two clearly different instruments, deliberately far apart in register.
def make(kind: str, notes, dur_total=12.0, seed=0):
    rng = np.random.default_rng(seed)
    n = int(dur_total * SR)
    buf = np.zeros(n, dtype=np.float64)
    for sec, midi, dur in notes:
        f = 440.0 * 2 ** ((midi - 69) / 12)
        a = int(sec * SR)
        ln = min(int(dur * SR), n - a)
        if ln <= 0:
            continue
        t = np.arange(ln) / SR
        if kind == "tone":
            env = np.exp(-2.0 * t) * np.minimum(1.0, t / 0.005)
            v = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2 * f * t))
        elif kind == "noise":
            env = np.exp(-14.0 * t)
            v = rng.standard_normal(ln) * 0.8 + 0.2 * np.sin(2 * np.pi * f * t)
        else:  # rich harmonics
            env = np.exp(-1.2 * t) * np.minimum(1.0, t / 0.02)
            v = sum(amp * np.sin(2 * np.pi * h * f * t)
                    for h, amp in ((1, 1.0), (2, 0.6), (3, 0.4), (4, 0.3),
                                   (5, 0.2), (6, 0.15)))
        buf[a:a + ln] += env * v
    return buf


# Low instrument plays in the bass register, high in the piano register.
low_notes = [(i * 0.5, 36, 0.45) for i in range(24)]
high_notes = [(i * 0.5, 72, 0.45) for i in range(24)]

cases = {
    "tone_low_vs_tone_high": ("tone", "tone"),
    "noise_low_vs_rich_high": ("noise", "rich"),
    "rich_low_vs_noise_high": ("rich", "noise"),
}

import subprocess  # noqa: E402

report = {}
for name, (low_kind, high_kind) in cases.items():
    low = make(low_kind, low_notes, seed=1)
    high = make(high_kind, high_notes, seed=2)
    mix = low + high
    peak = np.max(np.abs(mix)) or 1.0
    mix = mix / peak * 0.8
    wav = OUT / f"{name}.wav"
    sf.write(str(wav), mix.astype(np.float32), SR)
    print(f"\n=== {name} ===")
    print(f"  low={low_kind} high={high_kind}  {wav}")

    res = subprocess.run(
        [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
         "-o", str(OUT / f"sep_{name}"), str(wav)],
        capture_output=True, text=True, timeout=1800)
    if res.returncode != 0:
        print("  demucs failed:", res.stderr[-300:])
        continue
    stem_dir = OUT / f"sep_{name}" / "htdemucs_6s" / name
    got = {}
    for s in STEMS:
        p = stem_dir / f"{s}.wav"
        if p.is_file():
            y, _ = sf.read(str(p), always_2d=False, dtype="float32")
            y = np.asarray(y, dtype=np.float32)
            if y.ndim > 1:
                y = y.mean(axis=1)
            got[s] = float(np.sqrt(np.mean(y ** 2)))
    total = sum(got.values()) or 1.0
    print("  stem rms shares:")
    for s, v in sorted(got.items(), key=lambda kv: -kv[1]):
        print(f"    {s:7s} {v:.6f}  {100*v/total:5.1f}%")
    report[name] = {"low_kind": low_kind, "high_kind": high_kind, "rms": got}

out = Path(r"..\lingpu-re\out\timbre_separation_test.json")
out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nreport:", out.resolve())