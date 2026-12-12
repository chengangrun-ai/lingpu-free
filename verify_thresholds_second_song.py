"""Independently verify the tuned thresholds on the other song.

The reference song was used to pick thresholds, so it cannot prove anything about
generalisation. This runs both default and tuned settings on the user's own
accompaniment and reports what changes, so the claim rests on a second, different
piece of audio.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, ".")

SONG = Path(r"tests\_tmp\compare_song.mp3")
STEMS = Path(r"tests\_tmp\demucs_6s_real\htdemucs_6s\compare_song")
OUT = Path(r"..\lingpu-re\out")
BPM = 76.0  # local estimate for this song; recorded, not assumed exact

import basic_pitch
import basic_pitch.note_creation as infer
from basic_pitch.constants import AUDIO_SAMPLE_RATE, FFT_HOP
from basic_pitch.inference import Model, run_inference

model = Model(basic_pitch.ICASSP_2022_MODEL_PATH)
CACHE = Path(r"tests\_tmp\bp_cache_compare")
CACHE.mkdir(parents=True, exist_ok=True)

outputs = {}
for src in ("piano", "guitar", "bass", "vocals", "other"):
    p = STEMS / f"{src}.wav"
    if not p.is_file():
        continue
    cp = CACHE / f"{src}.npz"
    if cp.is_file():
        outputs[src] = dict(np.load(cp))
    else:
        print(f"inference {src}")
        o = run_inference(str(p), model, None)
        np.savez_compressed(cp, **o)
        outputs[src] = o
print("cached stems:", sorted(outputs))


def notes_for(src, onset, frame, min_ms):
    beat_sec = 60.0 / BPM
    min_len = int(np.round(min_ms / 1000 * (AUDIO_SAMPLE_RATE / FFT_HOP)))
    _m, events = infer.model_output_to_notes(
        outputs[src], onset_thresh=onset, frame_thresh=frame, min_note_len=min_len,
        min_freq=None, max_freq=None, multiple_pitch_bends=False,
        melodia_trick=False)
    return [{"pitch": int(p), "start": round(float(s) / beat_sec, 4),
             "dur": round(max(0.0625, (float(e) - float(s)) / beat_sec), 4),
             "vel": int(np.clip(round(float(a) * 127), 1, 127))}
            for (s, e, p, a, _b) in events]


CONFIGS = {
    "default 0.5/0.3/80": (0.5, 0.3, 80),
    "tuned  0.6/0.4/60": (0.6, 0.4, 60),
}

print()
print(f"{'config':22s} {'piano':>7s} {'guitar':>7s} {'bass':>7s} {'vocals':>7s} {'other':>7s} {'total':>7s}")
report = {}
for name, cfg in CONFIGS.items():
    counts = {}
    for src in outputs:
        counts[src] = len(notes_for(src, *cfg))
    total = sum(counts.values())
    report[name] = {"params": list(cfg), "counts": counts, "total": total}
    row = " ".join(f"{counts.get(s,0):7d}" for s in ("piano", "guitar", "bass", "vocals", "other"))
    print(f"{name:22s} {row} {total:7d}")

# Sanity: no config should produce implausible silence or absurd counts.
print()
for name, r in report.items():
    empty = [s for s, c in r["counts"].items() if c == 0]
    print(f"{name}: empty stems={empty or 'none'}")
    for s, c in r["counts"].items():
        dur = 212.0
        print(f"   {s:7s} {c:5d} notes  ({c/(dur/60):6.1f} per minute)")

out = OUT / "thresholds_on_user_song.json"
out.write_text(json.dumps({"song": str(SONG), "bpm_used": BPM,
                           "note": "Second-song check of the tuned thresholds.",
                           "configs": report}, ensure_ascii=False, indent=2),
               encoding="utf-8")
print()
print("report:", out.resolve())