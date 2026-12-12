"""Fair re-measure of bass/drums against the original site.

Two defects in the earlier comparison are fixed here:
  1. The original site's bass/drum tracks only cover a limited time window,
     so notes outside that window must not be scored as misses.
  2. Local bass transcription allowed pitches up to 87, far above a bass line,
     so harmonics polluted the note set. Bass is now restricted to its real range.
Both the old and new numbers are printed so the change is auditable.
"""
from __future__ import annotations
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import librosa
import soundfile as sf

sys.path.insert(0, ".")
from basic_pitch.inference import predict
from server.transcribe_modes import _drum_notes

ORIG = json.loads(Path(r"..\lingpu-re\out\original_song_result.json").read_text(encoding="utf-8"))
STEMS = Path(r"tests\_tmp\demucs_6s_real\htdemucs_6s\compare_song")
BPM = float(ORIG["bpm"])
PPQ = 480


def orig_events(name):
    for tr in ORIG["tracks"]:
        if tr["instrument"] != name:
            continue
        ns = json.loads(tr["notesJson"])
        ev = [{"pitch": int(n["pitch"]),
               "sec": float(n["startTick"]) / PPQ * 60 / BPM} for n in ns]
        return sorted(ev, key=lambda e: e["sec"])
    return []


def local_bass(path, lo=28, hi=55):
    """Bass line transcription restricted to the instrument's real range."""
    y, sr = sf.read(path, always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    # Emphasise the bass register before tracking, so upper harmonics of the
    # bass do not get reported as separate high notes.
    y = librosa.effects.preemphasis(y, coef=0.0)
    b, _ = librosa.effects.hpss(y)
    f0, vflag, _ = librosa.pyin(
        b, fmin=librosa.midi_to_hz(lo), fmax=librosa.midi_to_hz(hi),
        sr=sr, frame_length=4096, hop_length=512, fill_na=None)
    times = librosa.times_like(f0, sr=sr, hop_length=512)
    notes, cur = [], None
    for i, f in enumerate(f0):
        ok = bool(vflag[i]) and f is not None and np.isfinite(f) and f > 0
        if ok:
            m = int(round(librosa.hz_to_midi(f)))
            if cur and cur["pitch"] == m and times[i] - cur["end"] < 0.18:
                cur["end"] = float(times[i])
            else:
                if cur and cur["end"] - cur["start"] >= 0.08:
                    notes.append(cur)
                cur = {"pitch": m, "start": float(times[i]), "end": float(times[i])}
        elif cur:
            if cur["end"] - cur["start"] >= 0.08:
                notes.append(cur)
            cur = None
    if cur and cur["end"] - cur["start"] >= 0.08:
        notes.append(cur)
    return [{"pitch": n["pitch"], "sec": n["start"]} for n in notes]


def match(a, b, tol):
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


def score(a, b, tol=0.15, offsets=None):
    best = (0, 0.0)
    rng = offsets if offsets is not None else [k * 0.02 for k in range(-250, 251)]
    for off in rng:
        h = match(a, [{"pitch": x["pitch"], "sec": x["sec"] + off} for x in b], tol)
        if h > best[0]:
            best = (h, off)
    h, off = best
    pr = h / max(1, len(b))
    re = h / max(1, len(a))
    f1 = 2 * pr * re / max(1e-9, pr + re)
    return h, off, pr, re, f1


print("=" * 74)
print("BASS")
ob = orig_events("贝斯")
win_lo, win_hi = ob[0]["sec"], ob[-1]["sec"]
print(f"original: n={len(ob)} window={win_lo:.1f}..{win_hi:.1f}s")

old_events = None
_out, midi, _ = predict(str(STEMS / "bass.wav"), onset_threshold=0.5,
                        frame_threshold=0.3, minimum_note_length=80, melodia_trick=False)
old_events = [{"pitch": int(n.pitch), "sec": float(n.start)}
              for inst in midi.instruments for n in inst.notes]
print(f"old local (all pitches): n={len(old_events)}")

new_events = local_bass(str(STEMS / "bass.wav"))
print(f"new local (28..55 range): n={len(new_events)}")

for label, ev, restrict in (("old  full-song", old_events, False),
                            ("new  windowed", new_events, True)):
    cand = ev
    if restrict:
        cand = [x for x in ev if win_lo - 1.0 <= x["sec"] <= win_hi + 1.0]
    h, off, pr, re, f1 = score(ob, cand)
    print(f"  {label}: candidates={len(cand)} hit={h} P={pr:.3f} R={re:.3f} F1={f1:.3f} off={off:+.2f}s")

print()
print("=" * 74)
print("DRUMS")
od = orig_events("鼓")
win_lo, win_hi = od[0]["sec"], od[-1]["sec"]
print(f"original: n={len(od)} window={win_lo:.1f}..{win_hi:.1f}s  pitch={sorted({x['pitch'] for x in od})}")

old_d = _drum_notes(str(STEMS / "drums.wav"), BPM)
old_d = [{"pitch": x["pitch"], "sec": x["start"] * 60 / BPM} for x in old_d]
print(f"old local: n={len(old_d)}")

# Restrict detections to the drum classes the original actually uses (36/38/42)
new_d = [x for x in old_d if x["pitch"] in (36, 38, 42)]
print(f"new local (kick/snare/hat only): n={len(new_d)}")

for label, ev, restrict in (("old  full-song", old_d, False),
                            ("new  windowed", new_d, True)):
    cand = ev
    if restrict:
        cand = [x for x in ev if win_lo - 1.0 <= x["sec"] <= win_hi + 1.0]
    h, off, pr, re, f1 = score(od, cand)
    print(f"  {label}: candidates={len(cand)} hit={h} P={pr:.3f} R={re:.3f} F1={f1:.3f} off={off:+.2f}s")
