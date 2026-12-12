"""Why does a guitar stem fail to correlate with the guitar separation, when the
separated guitar sounds like a guitar?

The profile test showed the separated guitar and a real guitar have nearly the
same spectral shape (centroid ratio 1.01). So the misses are probably a timing
mismatch, not a timbre problem. This checks alignment directly.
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
OUT = Path(r"tests\_tmp\slakh\align")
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
    a = a[:n] - a[:n].mean()
    b = b[:n] - b[:n].mean()
    d = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / d) if d else 0.0


def best_lag(a, b, max_lag=2.0, sr=SR):
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    maxs = int(max_lag * sr)
    best = (-2.0, 0)
    for lag in range(-maxs, maxs + 1, int(0.01 * sr)):
        if lag >= 0:
            c = ncc(a[lag:], b[:n - lag]) if n - lag > sr else -2
        else:
            c = ncc(a[:n + lag], b[-lag:]) if n + lag > sr else -2
        if c > best[0]:
            best = (c, lag)
    return best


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
    gp = work / "sep" / "htdemucs_6s" / "mix" / "guitar.wav"
    if not gp.is_file():
        continue
    gy = load_bytes(gp.read_bytes())
    real = np.sum([s["y"][:ln] for s in stems if s["class"] == "Guitar"], axis=0)
    real = real[:min(len(real), len(gy))]

    c0 = ncc(real, gy)
    c_best, lag = best_lag(real, gy)
    improved = c_best > c0 + 0.05
    rows.append({"track": tid, "zero_lag": c0, "best": c_best,
                 "best_lag_sec": lag / SR, "gain": c_best - c0})
    print(f"{tid}: zero_lag={c0:.3f}  best={c_best:.3f} at {lag/SR:+.2f}s  "
          f"{'+' if improved else '='} {c_best-c0:+.3f}", flush=True)
    done += 1

print()
if rows:
    zl = [r["zero_lag"] for r in rows]
    bs = [r["best"] for r in rows]
    print(f"zero-lag correlation: mean={np.mean(zl):.3f}  median={np.median(zl):.3f}")
    print(f"best-lag correlation: mean={np.mean(bs):.3f}  median={np.median(bs):.3f}")
    print(f"tracks improved by shifting: {sum(1 for r in rows if r['gain']>0.05)}/{len(rows)}")
    lags = [abs(r["best_lag_sec"]) for r in rows]
    print(f"|best lag| median = {np.median(lags):.3f}s")

out = Path(r"..\lingpu-re\out\guitar_alignment.json")
out.write_text(json.dumps({"rows": rows,
    "mean_zero_lag": float(np.mean(zl)) if rows else None,
    "mean_best_lag": float(np.mean(bs)) if rows else None,
}, ensure_ascii=False, indent=2), encoding="utf-8")
print("report:", out.resolve())