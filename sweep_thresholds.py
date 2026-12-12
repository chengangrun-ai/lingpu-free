"""Sweep Basic Pitch thresholds against exact ground truth.

Model inference is run once per stem and cached; only the cheap post-processing
changes between candidates, so hundreds of configurations can be scored honestly.
"""
from __future__ import annotations
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, ".")

GT = Path(r"tests\_tmp\ref_render\ground_truth.json")
SEP = Path(r"tests\_tmp\ref_render\pipeline_in\htdemucs_6s\reference_song")
CACHE = Path(r"tests\_tmp\ref_render\bp_cache")
CACHE.mkdir(parents=True, exist_ok=True)

gt = json.loads(GT.read_text(encoding="utf-8"))
BPM = float(gt["bpm"])

STEM_MAP = {"钢琴": "piano", "木吉他": "guitar", "电吉他清音": "guitar",
            "贝斯": "bass", "鼓": "drums", "弦乐": "other", "人声": "vocals"}

truth = []
for name, ev in gt["tracks"].items():
    truth.extend({"pitch": e["pitch"], "sec": e["sec"]} for e in ev)
truth.sort(key=lambda e: e["sec"])
print(f"ground truth: {len(truth)} notes")

from basic_pitch.inference import Model, run_inference  # noqa: E402
import basic_pitch.note_creation as infer  # noqa: E402
from basic_pitch.constants import AUDIO_SAMPLE_RATE, FFT_HOP  # noqa: E402

import basic_pitch
model = Model(basic_pitch.ICASSP_2022_MODEL_PATH)

PITCHED = ("piano", "guitar", "bass", "vocals", "other")
outputs = {}
for src in PITCHED:
    cp = CACHE / f"{src}.npz"
    if cp.is_file():
        outputs[src] = dict(np.load(cp))
        print(f"cached {src}")
        continue
    print(f"running inference: {src}")
    out = run_inference(str(SEP / f"{src}.wav"), model, None)
    np.savez_compressed(cp, **{k: v for k, v in out.items()})
    outputs[src] = out
    print(f"  cached -> {cp}")


def notes_for(src, onset, frame, min_ms):
    out = outputs[src]
    min_len = int(np.round(min_ms / 1000 * (AUDIO_SAMPLE_RATE / FFT_HOP)))
    _midi, events = infer.model_output_to_notes(
        out, onset_thresh=onset, frame_thresh=frame, min_note_len=min_len,
        min_freq=None, max_freq=None, multiple_pitch_bends=False,
        melodia_trick=False)
    beat_sec = 60.0 / BPM
    return [{"pitch": int(p), "sec": float(s), "dur": float(e) - float(s)}
            for (s, e, p, _a, _b) in events]


def drum_notes(delta, wait):
    import librosa
    import soundfile as sf
    y, sr = sf.read(str(SEP / "drums.wav"), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    hop = 256
    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    frames = librosa.onset.onset_detect(onset_envelope=env, sr=sr, hop_length=hop,
                                        backtrack=False, units="frames",
                                        delta=delta, wait=wait)
    times = librosa.frames_to_time(frames, sr=sr, hop_length=hop)
    beat_sec = 60.0 / BPM
    res = []
    for tm in times:
        a = max(0, int((tm + 0.002) * sr))
        b = min(len(y), a + int(0.09 * sr))
        if b - a < 128:
            continue
        seg = y[a:b]
        spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
        freqs = np.fft.rfftfreq(len(seg), 1 / sr)
        tot = float(np.sum(spec ** 2)) + 1e-12
        low = float(np.sum(spec[freqs < 150] ** 2)) / tot
        high = float(np.sum(spec[freqs > 5000] ** 2)) / tot
        p = 36 if low > 0.50 else (42 if high > 0.40 else 38)
        res.append({"pitch": p, "sec": float(tm), "dur": 0.12})
    return res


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


def score_cfg(onset, frame, min_ms, drum_delta, drum_wait):
    local = []
    for src in PITCHED:
        for n in notes_for(src, onset, frame, min_ms):
            local.append({"pitch": n["pitch"], "sec": n["sec"]})
    for n in drum_notes(drum_delta, drum_wait):
        local.append({"pitch": n["pitch"], "sec": n["sec"]})
    h = match(truth, local)
    pr = h / max(1, len(local))
    re = h / max(1, len(truth))
    f1 = 2 * pr * re / max(1e-9, pr + re)
    return h, len(local), pr, re, f1


print()
print("baseline (defaults 0.5 / 0.3 / 80ms, drums delta .18 wait 4):")
b = score_cfg(0.5, 0.3, 80, 0.18, 4)
print(f"  notes={b[1]} P={b[2]:.3f} R={b[3]:.3f} F1={b[4]:.3f}")

best = (b[4], 0.5, 0.3, 80, 0.18, 4)
print()
print("sweeping...")
for onset in (0.4, 0.5, 0.6, 0.7, 0.8):
    for frame in (0.2, 0.3, 0.4, 0.5, 0.6):
        for min_ms in (60, 80, 120, 160):
            r = score_cfg(onset, frame, min_ms, 0.18, 4)
            if r[4] > best[0]:
                best = (r[4], onset, frame, min_ms, 0.18, 4)
                print(f"  new best F1={r[4]:.3f} onset={onset} frame={frame} "
                      f"min_ms={min_ms} notes={r[1]} P={r[2]:.3f} R={r[3]:.3f}")

print()
print("sweeping drum detector with the best pitch config...")
_, bo, bf, bm, _bd, _bw = best
for d in (0.10, 0.14, 0.18, 0.22, 0.28):
    for w in (2, 3, 4, 6, 8):
        r = score_cfg(bo, bf, bm, d, w)
        if r[4] > best[0]:
            best = (r[4], bo, bf, bm, d, w)
            print(f"  new best F1={r[4]:.3f} drum_delta={d} drum_wait={w} "
                  f"notes={r[1]} P={r[2]:.3f} R={r[3]:.3f}")

print()
print("=" * 60)
print(f"BEST: F1={best[0]:.3f}")
print(f"  onset_threshold = {best[1]}")
print(f"  frame_threshold = {best[2]}")
print(f"  minimum_note_length_ms = {best[3]}")
print(f"  drum_delta = {best[4]}")
print(f"  drum_wait = {best[5]}")

out = Path(r"..\lingpu-re\out\threshold_sweep.json")
out.write_text(json.dumps({
    "baseline": {"onset": 0.5, "frame": 0.3, "min_ms": 80, "drum_delta": 0.18,
                 "drum_wait": 4, "notes": b[1], "precision": b[2],
                 "recall": b[3], "f1": b[4]},
    "best": {"onset": best[1], "frame": best[2], "min_ms": best[3],
             "drum_delta": best[4], "drum_wait": best[5], "f1": best[0]},
    "ground_truth_notes": len(truth),
}, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("report:", out.resolve())
