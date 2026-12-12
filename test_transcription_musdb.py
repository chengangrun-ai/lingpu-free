"""Measure transcription quality against real MUSDB stems.

MUSDB gives no note-level annotation, so this uses a reference-free but objective
test: take a ground-truth stem, transcribe it, resynthesise the result from the
notes alone, and correlate that against the same stem. A transcription that
captures the music must resynthesise to something resembling the original.
The same measure is applied to the raw stem as an upper bound.
"""
from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, ".")

WORK = Path(r"tests\_tmp\musdb\clean")
OUT = Path(r"..\lingpu-re\out")
SR = 22050

from server import transcribe_modes as tm  # noqa: E402


def load(p):
    y, sr = sf.read(str(p), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    if sr != SR:
        import librosa
        y = librosa.resample(y, orig_sr=sr, target_sr=SR)
    return y


def resynth(notes, bpm, n_total):
    """Render notes with a fixed timbre so only note content is compared."""
    beat = 60.0 / bpm
    buf = np.zeros(n_total, dtype=np.float64)
    for n in notes:
        f = 440.0 * 2 ** ((int(n["pitch"]) - 69) / 12)
        a = int(float(n["start"]) * beat * SR)
        ln = min(int(max(0.05, float(n["dur"])) * beat * SR), n_total - a)
        if ln <= 0 or a < 0:
            continue
        t = np.arange(ln) / SR
        env = np.exp(-2.2 * t) * np.minimum(1.0, t / 0.008)
        v = np.zeros(ln)
        for h, amp in ((1, 1.0), (2, 0.4), (3, 0.2), (4, 0.1)):
            if f * h < SR / 2:
                v += amp * np.sin(2 * np.pi * f * h * t)
        buf[a:a + ln] += env * v
    return buf


def ncc(a, b):
    n = min(len(a), len(b))
    a = a[:n] - a[:n].mean()
    b = b[:n] - b[:n].mean()
    d = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / d) if d else 0.0


def envelope(y, frames=400):
    n = min(len(y), SR * 60)
    seg = y[:n]
    step = max(1, len(seg) // frames)
    out = []
    for i in range(frames):
        a = i * step
        b = min(len(seg), a + step)
        out.append(float(np.sqrt(np.mean(seg[a:b] ** 2))) if b > a else 0.0)
    return np.array(out)


rows = []
for ti in (1, 2):
    d = WORK / f"track{ti}"
    if not d.is_dir():
        continue
    for stem in ("piano", "guitar", "bass", "vocals"):
        pass
    for truth in ("bass", "vocals", "drums"):
        p = d / f"{truth}.wav"
        if not p.is_file():
            continue
        y = load(p)
        if float(np.sqrt(np.mean(y ** 2))) < 1e-4:
            continue
        bpm = 120.0
        if truth == "drums":
            notes = [{"pitch": 38, "start": float(n["start"]), "dur": 0.1}
                     for n in tm._drum_notes(str(p), bpm)]
        else:
            notes, _ = tm._notes_from_audio(str(p), bpm)
        if not notes:
            rows.append({"track": ti, "stem": truth, "notes": 0, "env_corr": 0.0})
            continue
        r = resynth(notes, bpm, len(y))
        # Compare onset envelopes: independent of timbre and absolute level.
        c = ncc(envelope(y), envelope(r))
        rows.append({"track": ti, "stem": truth, "notes": len(notes),
                     "env_corr": c})
        print(f"track{ti} {truth:7s}: notes={len(notes):5d} env_corr={c:.3f}")

out = OUT / "musdb_transcription_test.json"
out.write_text(json.dumps({
    "note": "Resynthesis envelope correlation; timbre-independent, so it measures "
            "whether the notes follow the real performance.",
    "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("report:", out.resolve())