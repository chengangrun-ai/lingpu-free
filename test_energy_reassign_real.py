"""Re-test energy-based note reassignment on REAL data.

The earlier 0.275 accuracy for "assign each note to the stem with most band
energy" was measured on the synthetic reference song, which later proved
unsuitable. This repeats the measurement on Slakh real instrument stems, where
both the audio and the instrument identity are known.
"""
from __future__ import annotations
import io
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf

sys.path.insert(0, ".")

PQ = Path(r"tests\_tmp\slakh\test-00001.parquet")
OUT = Path(r"tests\_tmp\slakh\reassign")
OUT.mkdir(parents=True, exist_ok=True)
MAX_TRACKS = 12
SEG = 20.0
STEMS = ("vocals", "drums", "bass", "other", "piano", "guitar")

t = pq.read_table(PQ).to_pydict()
songs = defaultdict(list)
for audio, cls, d in zip(t["audio"], t["inst_class"], t["audio_dir"]):
    songs[d].append({"bytes": audio["bytes"], "class": cls})


def load_bytes(b):
    y, sr = sf.read(io.BytesIO(b), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    return y, sr


def band_energy(y, sr, pitch, sec, win=0.06):
    f0 = 440.0 * 2 ** ((pitch - 69) / 12)
    a = max(0, int(sec * sr) - int(win * sr))
    b = min(len(y), int(sec * sr) + int(win * sr))
    if b - a < 256:
        return 0.0
    seg = y[a:b] * np.hanning(b - a)
    spec = np.abs(np.fft.rfft(seg))
    freqs = np.fft.rfftfreq(len(seg), 1 / sr)
    band = (freqs >= f0 * 0.94) & (freqs <= f0 * 1.06)
    return float(np.sum(spec[band] ** 2)) if band.any() else 0.0


EXPECT = {"Piano": "piano", "Guitar": "guitar", "Bass": "bass",
          "Strings": "other", "Strings (continued)": "other"}

from server import transcribe_modes as tm  # noqa: E402

rows = []
done = 0
for d in sorted(songs):
    if done >= MAX_TRACKS:
        break
    insts = songs[d]
    if not ({"Piano", "Guitar", "Bass"} & {i["class"] for i in insts}):
        continue
    stems = [{**i, "y": load_bytes(i["bytes"])[0]} for i in insts]
    sr = load_bytes(insts[0]["bytes"])[1]
    ln = min(int(SEG * sr), *(len(s["y"]) for s in stems))
    if ln < sr:
        continue
    mix = np.zeros(ln, dtype=np.float32)
    for s in stems:
        mix += s["y"][:ln]
    peak = float(np.max(np.abs(mix))) or 1.0
    if peak > 1.0:
        mix /= peak

    tid = Path(d).name
    work = OUT / tid
    work.mkdir(parents=True, exist_ok=True)
    sf.write(str(work / "mix.wav"), mix, sr)
    res = subprocess.run(
        [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
         "-o", str(work / "sep"), str(work / "mix.wav")],
        capture_output=True, text=True, timeout=3600)
    if res.returncode != 0:
        continue
    sd = work / "sep" / "htdemucs_6s" / "mix"

    sep_audio = {}
    for s in STEMS:
        p = sd / f"{s}.wav"
        if p.is_file():
            y, ssr = sf.read(str(p), always_2d=False, dtype="float32")
            y = np.asarray(y, dtype=np.float32)
            if y.ndim > 1:
                y = y.mean(axis=1)
            if ssr != sr:
                import librosa
                y = librosa.resample(y, orig_sr=ssr, target_sr=sr)
            sep_audio[s] = y[:ln]

    # Transcribe each separated stem.
    bpm = 120.0
    beat_sec = 60.0 / bpm
    notes_by_stem = {}
    for s, y in sep_audio.items():
        tmp = work / f"t_{s}.wav"
        sf.write(str(tmp), y, sr)
        ns, _ = tm._notes_from_audio(str(tmp), bpm)
        notes_by_stem[s] = [{"pitch": int(n["pitch"]),
                             "sec": float(n["start"]) * beat_sec} for n in ns]

    # Count how many notes each separated stem contributed, and how many of
    # those notes sit in a band where that stem genuinely dominates.
    for s, notes in notes_by_stem.items():
        own = 0
        for n in notes:
            energies = {k: band_energy(v, sr, n["pitch"], n["sec"])
                        for k, v in sep_audio.items()}
            if not energies:
                continue
            if max(energies.items(), key=lambda kv: kv[1])[0] == s:
                own += 1
        rows.append({"track": tid, "stem": s, "notes": len(notes),
                     "energy_agrees": own,
                     "agree_ratio": own / max(1, len(notes))})
    done += 1
    print(f"{tid}: " + " ".join(f"{s}={len(notes_by_stem.get(s, []))}"
                               for s in STEMS), flush=True)

print()
agg = defaultdict(lambda: [0, 0])
for r in rows:
    agg[r["stem"]][0] += r["energy_agrees"]
    agg[r["stem"]][1] += r["notes"]
print(f"{'stem':8s} {'notes':>7s} {'energy_agrees':>14s} {'ratio':>7s}")
for s in STEMS:
    a, b = agg[s]
    if b:
        print(f"{s:8s} {b:7d} {a:14d} {a/b:7.3f}")

tot_a = sum(v[0] for v in agg.values())
tot_b = sum(v[1] for v in agg.values())
print()
print(f"OVERALL: {tot_a}/{tot_b} = {tot_a/max(1,tot_b):.3f} of transcribed notes sit "
      f"in a band where their own stem dominates")

out = Path(r"..\lingpu-re\out\energy_reassign_real.json")
out.write_text(json.dumps({"tracks": done, "per_stem": {
    s: {"agrees": agg[s][0], "notes": agg[s][1]} for s in STEMS},
    "overall": {"agrees": tot_a, "notes": tot_b,
                "ratio": tot_a / max(1, tot_b)}}, ensure_ascii=False, indent=2),
    encoding="utf-8")
print("report:", out.resolve())