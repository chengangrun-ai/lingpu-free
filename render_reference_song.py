"""Render the original site's reference score to audio, then run our pipeline on it.

This gives a second, independent test case where the ground truth is known
exactly (the score itself), so accuracy is measured against real MIDI instead of
an unknown reference. The song is synthesised locally with a GM-style additive
synthesiser, then separated and transcribed exactly like an uploaded song.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, ".")

REF = Path(r"..\lingpu-re\out\original_ref_haikuo.json")
OUT = Path(r"tests\_tmp\ref_render")
OUT.mkdir(parents=True, exist_ok=True)
SR = 44100
PPQ = 480

ref = json.loads(REF.read_text(encoding="utf-8"))
bpm = float(ref["bpm"])
beat = 60.0 / bpm
print(f"reference: {ref['name']} bpm={bpm} tracks={len(ref['tracks'])}")

# Track -> synthesis parameters. Drum track uses noise/tone transients.
TRACK_CFG = {
    "钢琴": {"partials": [(1, 1.0), (2, 0.42), (3, 0.22), (4, 0.11)], "decay": 2.6, "gain": 0.30},
    "木吉他": {"partials": [(1, 1.0), (2, 0.30), (3, 0.12)], "decay": 2.0, "gain": 0.26},
    "电吉他清音": {"partials": [(1, 1.0), (2, 0.25), (3, 0.10)], "decay": 1.6, "gain": 0.22},
    "贝斯": {"partials": [(1, 1.0), (2, 0.35), (3, 0.12)], "decay": 1.2, "gain": 0.34},
    "弦乐": {"partials": [(1, 1.0), (2, 0.40), (3, 0.24), (4, 0.14)], "decay": 0.6, "gain": 0.24},
    "人声": {"partials": [(1, 1.0), (2, 0.55), (3, 0.30)], "decay": 1.0, "gain": 0.28},
}

tracks = {}
total_sec = 0.0
for tr in ref["tracks"]:
    name = tr["instrument"]
    if name.endswith("·原声"):
        continue
    notes = json.loads(tr.get("notesJson") or "[]")
    if not notes:
        continue
    tracks[name] = notes
    for n in notes:
        total_sec = max(total_sec, (n["startTick"] + n["durationTicks"]) / PPQ * beat)

print(f"length: {total_sec:.1f}s  audio-track count: {len(tracks)}")
n_samples = int(total_sec * SR) + SR
mix = np.zeros(n_samples, dtype=np.float64)


def rng(seed):
    return np.random.default_rng(seed)


def synth_note(buf, start, dur, midi, cfg, seed):
    f = 440.0 * 2 ** ((midi - 69) / 12)
    a = int(start * SR)
    n = int(min(dur, 0.0 + 4.0) * SR)
    if a >= len(buf) or n <= 0:
        return
    n = min(n, len(buf) - a)
    t = np.arange(n) / SR
    env = np.exp(-cfg["decay"] * t)
    env *= np.minimum(1.0, t / 0.01)
    v = np.zeros(n)
    for h, amp in cfg["partials"]:
        if f * h < SR / 2:
            v += amp * np.sin(2 * np.pi * f * h * t)
    buf[a:a + n] += cfg["gain"] * env * v


def synth_drum(buf, start, pitch, seed):
    a = int(start * SR)
    if a >= len(buf):
        return
    r = rng(seed)
    if pitch == 36:  # kick
        n = min(int(0.30 * SR), len(buf) - a)
        t = np.arange(n) / SR
        fr = 120 * np.exp(-22 * t) + 42
        buf[a:a + n] += 0.55 * np.exp(-9 * t) * np.sin(2 * np.pi * fr * t)
    elif pitch == 38:  # snare
        n = min(int(0.18 * SR), len(buf) - a)
        t = np.arange(n) / SR
        noise = r.standard_normal(n)
        buf[a:a + n] += 0.36 * np.exp(-26 * t) * (noise * 0.8 + 0.3 * np.sin(2 * np.pi * 195 * t))
    else:  # hats and others
        n = min(int(0.07 * SR), len(buf) - a)
        t = np.arange(n) / SR
        buf[a:a + n] += 0.16 * np.exp(-60 * t) * r.standard_normal(n)


seed = 1
for name, notes in tracks.items():
    if name == "鼓":
        for n in notes:
            synth_drum(mix, n["startTick"] / PPQ * beat, int(n["pitch"]), seed)
            seed += 1
        continue
    cfg = TRACK_CFG.get(name, TRACK_CFG["钢琴"])
    for n in notes:
        synth_note(mix, n["startTick"] / PPQ * beat,
                   n["durationTicks"] / PPQ * beat, int(n["pitch"]), cfg, seed)
        seed += 1

peak = float(np.max(np.abs(mix))) or 1.0
mix = mix / peak * 0.85
wav = OUT / "reference_song.wav"
sf.write(str(wav), mix.astype(np.float32), SR)
print(f"rendered: {wav}  {len(mix)/SR:.1f}s  {wav.stat().st_size/1e6:.1f}MB")

# Ground truth per track for later scoring.
truth = {name: [{"pitch": int(n["pitch"]),
                 "sec": n["startTick"] / PPQ * beat,
                 "dur": n["durationTicks"] / PPQ * beat} for n in notes]
         for name, notes in tracks.items()}
(OUT / "ground_truth.json").write_text(
    json.dumps({"bpm": bpm, "name": ref["name"], "tracks": truth}, ensure_ascii=False),
    encoding="utf-8")
print("ground truth saved:", OUT / "ground_truth.json")
for k, v in truth.items():
    print(f"  {k}: {len(v)} notes")
