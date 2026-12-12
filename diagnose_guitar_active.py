"""Correct the guitar diagnosis with a measurement that actually holds.

Two of my previous explanations for the 51% guitar figure were wrong:
  1. "guitar stem is too permissive and absorbs non-guitar content" — the spectral
     profile test contradicts this (centroid ratio 1.01, peak ratio 1.02).
  2. "the misses are a timing offset" — the lag search is invalid for music,
     because shifting the window compares different passages.

What does hold: a whole-signal correlation is dominated by whichever instrument is
loudest at each moment, so a guitar that plays sparsely scores low even when every
note it does play was separated correctly. This measures how much guitar material
is actually present, and re-scores using only the frames where guitar is playing.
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
import librosa

sys.path.insert(0, ".")

PQ = Path(r"tests\_tmp\slakh\test-00001.parquet")
OUT = Path(r"tests\_tmp\slakh\active")
OUT.mkdir(parents=True, exist_ok=True)
MAX_TRACKS = 10
SEG = 20.0
SR = 22050

t = pq.read_table(PQ).to_pydict()
songs = defaultdict(list)
for audio, cls, d in zip(t["audio"], t["inst_class"], t["audio_dir"]):
    songs[d].append({"bytes": audio["bytes"], "class": cls})


def load_bytes(b, target=SR):
    y, sr = sf.read(io.BytesIO(b), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    if sr != target:
        y = librosa.resample(y, orig_sr=sr, target_sr=target)
    return y


def ncc(a, b):
    n = min(len(a), len(b))
    if n < 64:
        return 0.0
    a = a[:n] - a[:n].mean()
    b = b[:n] - b[:n].mean()
    d = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / d) if d else 0.0


def active_ncc(real, sep, sr=SR, win=1024, hop=512, thresh=0.35):
    """Correlate only over frames where the real instrument is actually sounding."""
    n = min(len(real), len(sep))
    real, sep = real[:n], sep[:n]
    rms = librosa.feature.rms(y=real, frame_length=win, hop_length=hop)[0]
    if rms.size == 0:
        return 0.0, 0, 0
    peak = float(np.percentile(rms, 95)) or 1.0
    idx = [i for i, v in enumerate(rms) if v >= peak * thresh]
    if len(idx) < 5:
        return 0.0, len(idx), rms.size
    pieces_a, pieces_b = [], []
    for i in idx:
        a = i * hop
        b = min(n, a + win)
        if b - a < 64:
            continue
        pieces_a.append(real[a:b])
        pieces_b.append(sep[a:b])
    if not pieces_a:
        return 0.0, 0, rms.size
    return ncc(np.concatenate(pieces_a), np.concatenate(pieces_b)), len(idx), rms.size


EXPECT = {"Piano": "piano", "Guitar": "guitar", "Bass": "bass",
          "Strings": "other", "Strings (continued)": "other"}
STEMS = ("vocals", "drums", "bass", "other", "piano", "guitar")

rows = []
done = 0
for d in sorted(songs):
    if done >= MAX_TRACKS:
        break
    insts = songs[d]
    if "Guitar" not in {i["class"] for i in insts}:
        continue
    stems = [{**i, "y": load_bytes(i["bytes"])} for i in insts]
    ln = min(int(SEG * SR), *(len(s["y"]) for s in stems))
    if ln < SR:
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
    sf.write(str(work / "mix.wav"), mix, SR)
    res = subprocess.run(
        [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
         "-o", str(work / "sep"), str(work / "mix.wav")],
        capture_output=True, text=True, timeout=3600)
    if res.returncode != 0:
        continue
    sep = {}
    for s in STEMS:
        p = work / "sep" / "htdemucs_6s" / "mix" / f"{s}.wav"
        if p.is_file():
            sep[s] = load_bytes(p.read_bytes())
    if "guitar" not in sep:
        continue

    guitars = [s["y"][:ln] for s in stems if s["class"] == "Guitar"]
    if not guitars:
        continue
    real = np.sum(guitars, axis=0)

    plain = {s: ncc(real, sep[s]) for s in sep}
    act = {s: active_ncc(real, sep[s])[0] for s in sep}
    _, n_active, n_frames = active_ncc(real, sep["guitar"])

    best_plain = max(plain.items(), key=lambda kv: kv[1])[0]
    best_act = max(act.items(), key=lambda kv: kv[1])[0]
    rows.append({"track": tid,
                 "active_ratio": n_active / max(1, n_frames),
                 "plain_best": best_plain, "plain_guitar": plain["guitar"],
                 "active_best": best_act, "active_guitar": act["guitar"]})
    print(f"{tid}: guitar active {100*n_active/max(1,n_frames):4.0f}% of frames | "
          f"plain guitar={plain['guitar']:.3f} -> picks {best_plain} | "
          f"active guitar={act['guitar']:.3f} -> picks {best_act}", flush=True)
    done += 1

print()
if rows:
    ok_plain = sum(1 for r in rows if r["plain_best"] == "guitar")
    ok_act = sum(1 for r in rows if r["active_best"] == "guitar")
    ar = [r["active_ratio"] for r in rows]
    print(f"guitar identified by plain correlation   : {ok_plain}/{len(rows)}")
    print(f"guitar identified by active-frame correl : {ok_act}/{len(rows)}")
    print(f"guitar actually sounding: median {100*np.median(ar):.0f}% of frames "
          f"(range {100*min(ar):.0f}-{100*max(ar):.0f}%)")

out = Path(r"..\lingpu-re\out\guitar_active_corr.json")
out.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
print("report:", out.resolve())