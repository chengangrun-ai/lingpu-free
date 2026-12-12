"""Check whether the tuned thresholds generalise, using a held-out split.

The threshold sweep picked parameters on the whole reference song. To test
whether that choice is real or just fitted noise, the song is split in time:
tune on the first half, evaluate on the second half (and the reverse).
"""
from __future__ import annotations
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, ".")

GT = Path(r"tests\_tmp\ref_render\ground_truth.json")
CACHE = Path(r"tests\_tmp\ref_render\bp_cache")
gt = json.loads(GT.read_text(encoding="utf-8"))
BPM = float(gt["bpm"])

truth = []
for name, ev in gt["tracks"].items():
    truth.extend({"pitch": e["pitch"], "sec": e["sec"]} for e in ev)
truth.sort(key=lambda e: e["sec"])
span = max(t["sec"] for t in truth)
mid = span / 2
print(f"span {span:.1f}s, split at {mid:.1f}s")


def match(a, b, tol=0.12):
    byp = defaultdict(list)
    for x in b:
        byp[x["pitch"]].append(x["sec"])
    for v in byp.values():
        v.sort()
    used = defaultdict(set)
    hit = 0
    for x in a:
        best, bd = None, tol + 1
        for i, t in enumerate(byp.get(x["pitch"], ())):
            if i in used[x["pitch"]]:
                continue
            d = abs(t - x["sec"])
            if d < bd:
                best, bd = i, d
            if t > x["sec"] + tol:
                break
        if best is not None and bd <= tol:
            used[x["pitch"]].add(best)
            hit += 1
    return hit


import basic_pitch
import basic_pitch.note_creation as infer
from basic_pitch.constants import AUDIO_SAMPLE_RATE, FFT_HOP

outputs = {p.stem: dict(np.load(p)) for p in CACHE.glob("*.npz")}
PITCHED = ("piano", "guitar", "bass", "vocals", "other")


def all_notes(onset, frame, min_ms):
    beat_sec = 60.0 / BPM
    min_len = int(np.round(min_ms / 1000 * (AUDIO_SAMPLE_RATE / FFT_HOP)))
    out = []
    for src in PITCHED:
        _m, events = infer.model_output_to_notes(
            outputs[src], onset_thresh=onset, frame_thresh=frame,
            min_note_len=min_len, min_freq=None, max_freq=None,
            multiple_pitch_bends=False, melodia_trick=False)
        out.extend({"pitch": int(p), "sec": float(s)} for (s, e, p, _a, _b) in events)
    return out


def drum_notes(delta, wait):
    import librosa
    import soundfile as sf
    y, sr = sf.read(str(Path(r"tests\_tmp\ref_render\pipeline_in\htdemucs_6s\reference_song\drums.wav")),
                    always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    hop = 256
    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    frames = librosa.onset.onset_detect(onset_envelope=env, sr=sr, hop_length=hop,
                                        backtrack=False, units="frames",
                                        delta=delta, wait=wait)
    times = librosa.frames_to_time(frames, sr=sr, hop_length=hop)
    return [{"pitch": 38, "sec": float(t)} for t in times]


def f1_on(notes, truth_set):
    h = match(truth_set, notes)
    pr = h / max(1, len(notes))
    re = h / max(1, len(truth_set))
    return h, pr, re, 2 * pr * re / max(1e-9, pr + re)


def build(onset, frame, min_ms, dd, dw):
    return all_notes(onset, frame, min_ms) + drum_notes(dd, dw)


CONFIGS = {
    "default 0.5/0.3/80": (0.5, 0.3, 80, 0.14, 6),
    "tuned 0.6/0.4/60": (0.6, 0.4, 60, 0.14, 6),
    "mid 0.55/0.35/80": (0.55, 0.35, 80, 0.16, 5),
}

first = [t for t in truth if t["sec"] < mid]
second = [t for t in truth if t["sec"] >= mid]
print(f"truth: first half {len(first)}, second half {len(second)}")
print()

for name, cfg in CONFIGS.items():
    notes = build(*cfg)
    n1 = [n for n in notes if n["sec"] < mid]
    n2 = [n for n in notes if n["sec"] >= mid]
    _, p1, r1, f1a = f1_on(n1, first)
    _, p2, r2, f1b = f1_on(n2, second)
    _, pa, ra, fa = f1_on(notes, truth)
    print(f"{name}")
    print(f"   first half : P={p1:.3f} R={r1:.3f} F1={f1a:.3f}")
    print(f"   second half: P={p2:.3f} R={r2:.3f} F1={f1b:.3f}")
    print(f"   whole song : P={pa:.3f} R={ra:.3f} F1={fa:.3f}")
    print()

out = Path(r"..\lingpu-re\out\threshold_holdout.json")
rows = []
for name, cfg in CONFIGS.items():
    notes = build(*cfg)
    n1 = [n for n in notes if n["sec"] < mid]
    n2 = [n for n in notes if n["sec"] >= mid]
    _, p1, r1, f1a = f1_on(n1, first)
    _, p2, r2, f1b = f1_on(n2, second)
    _, pa, ra, fa = f1_on(notes, truth)
    rows.append({"config": name, "params": list(cfg),
                 "first_half": {"precision": p1, "recall": r1, "f1": f1a},
                 "second_half": {"precision": p2, "recall": r2, "f1": f1b},
                 "whole": {"precision": pa, "recall": ra, "f1": fa,
                           "notes": len(notes)}})
out.write_text(json.dumps({"split_sec": mid, "truth": len(truth), "rows": rows},
                          ensure_ascii=False, indent=2), encoding="utf-8")
print("report:", out.resolve())