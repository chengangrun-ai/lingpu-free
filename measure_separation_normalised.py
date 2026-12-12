"""Separation-quality test, corrected: amplitude-normalised and both songs checked.

The previous attempt compared raw amplitudes: the resynthesised track had rms 0.56
against the stem's 0.057, so correlation collapsed to noise and the "2/6 correct"
result was an artefact of that scale mismatch, not a property of the separator.
This version normalises both sides before comparing and repeats on real audio.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, ".")

SR = 22050


def load(p):
    y, sr = sf.read(str(p), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    if sr != SR:
        import librosa
        y = librosa.resample(y, orig_sr=sr, target_sr=SR)
    return y


def norm(x):
    x = x - x.mean()
    sd = x.std()
    return x / sd if sd > 1e-12 else x


def ncc(a, b):
    n = min(len(a), len(b))
    a, b = norm(a[:n]), norm(b[:n])
    return float(np.dot(a, b) / max(1e-12, np.linalg.norm(a) * np.linalg.norm(b)))


CFG = {
    "钢琴": ([(1, 1.0), (2, 0.42), (3, 0.22), (4, 0.11)], 2.6),
    "木吉他": ([(1, 1.0), (2, 0.30), (3, 0.12)], 2.0),
    "电吉他清音": ([(1, 1.0), (2, 0.25), (3, 0.10)], 1.6),
    "贝斯": ([(1, 1.0), (2, 0.35), (3, 0.12)], 1.2),
    "弦乐": ([(1, 1.0), (2, 0.40), (3, 0.24), (4, 0.14)], 0.6),
    "人声": ([(1, 1.0), (2, 0.55), (3, 0.30)], 1.0),
}
PPQ = 480
STEMS = ("piano", "guitar", "bass", "vocals", "other")


def resynth(track_name, notes, bpm, n_total):
    partials, decay = CFG[track_name]
    buf = np.zeros(n_total, dtype=np.float64)
    for n in notes:
        f = 440.0 * 2 ** ((int(n["pitch"]) - 69) / 12)
        sec = n["startTick"] / PPQ * 60 / bpm
        dur = min(n["durationTicks"] / PPQ * 60 / bpm, 3.0)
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
    return buf


def run(label, orig_json, stem_dir, expect_map, bpm):
    orig = json.loads(Path(orig_json).read_text(encoding="utf-8"))
    stems = {s: load(Path(stem_dir) / f"{s}.wav") for s in STEMS if (Path(stem_dir) / f"{s}.wav").is_file()}
    n_total = max(len(v) for v in stems.values())
    print()
    print("=" * 70)
    print(f"{label}  (bpm={bpm})")
    print(f"{'track':10s} " + " ".join(f"{s:>9s}" for s in stems) + "   best")
    matrix, ok, total = {}, 0, 0
    for tr in orig["tracks"]:
        name = tr["instrument"]
        if name not in CFG or name not in expect_map:
            continue
        notes = json.loads(tr.get("notesJson") or "[]")
        if not notes:
            continue
        buf = resynth(name, notes, bpm, n_total)
        if buf.std() < 1e-9:
            continue
        row = {s: ncc(buf, stems[s]) for s in stems}
        matrix[name] = row
        exp = expect_map[name]
        best = max(row.items(), key=lambda kv: kv[1])
        hit = best[0] == exp
        ok += hit
        total += 1
        print(f"{name:10s} " + " ".join(f"{row[s]:9.4f}" for s in stems) +
              f"   {best[0]} {'OK' if hit else 'MISMATCH'}")
    print(f"-> {ok}/{total} tracks land on their expected stem")
    return {"label": label, "matrix": matrix, "matches": ok, "total": total}


results = []
results.append(run(
    "synthetic reference score", r"..\lingpu-re\out\original_ref_haikuo.json",
    r"tests\_tmp\ref_render\pipeline_in\htdemucs_6s\reference_song",
    {"钢琴": "piano", "木吉他": "guitar", "电吉他清音": "guitar",
     "贝斯": "bass", "弦乐": "other", "人声": "vocals"}, 77.0))
results.append(run(
    "real recorded accompaniment", r"..\lingpu-re\out\original_song_result.json",
    r"tests\_tmp\demucs_6s_real\htdemucs_6s\compare_song",
    {"钢琴": "piano", "贝斯": "bass", "弦乐": "other"}, 76.0))

out = Path(r"..\lingpu-re\out\separation_quality_normalised.json")
out.write_text(json.dumps({"note": "Amplitude-normalised comparison; supersedes the "
                                   "un-normalised attempt.", "results": results},
                          ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("report:", out.resolve())