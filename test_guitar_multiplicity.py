"""Does the number of simultaneous guitars predict whether guitar lands correctly?

Slakh tracks often contain 4-6 guitar parts playing at once, which is unusual for
real music. If the misses cluster in those tracks, the cause is the model's
guitar capacity, not the assignment rule.
"""
from __future__ import annotations
import io
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf
import librosa

sys.path.insert(0, ".")

PQ = Path(r"tests\_tmp\slakh\test-00001.parquet")
OUT = Path(r"tests\_tmp\slakh\multigtr")
OUT.mkdir(parents=True, exist_ok=True)
MAX_TRACKS = 20
SEG = 20.0
SR = 22050
STEMS = ("vocals", "drums", "bass", "other", "piano", "guitar")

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


rows = []
done = 0
for d in sorted(songs):
    if done >= MAX_TRACKS:
        break
    insts = songs[d]
    if "Guitar" not in {i["class"] for i in insts}:
        continue
    n_gtr = sum(1 for i in insts if i["class"] == "Guitar")
    n_total = len(insts)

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
    real = np.sum(guitars, axis=0)
    row = {s: ncc(real, sep[s]) for s in sep}
    best = max(row.items(), key=lambda kv: kv[1])[0]
    ok = best == "guitar"
    # How much of the mix energy is guitar?
    gtr_share = float(np.sum(real ** 2) / (np.sum(mix ** 2) + 1e-12))
    rows.append({"track": tid, "n_guitars": n_gtr, "n_instruments": n_total,
                 "guitar_share": gtr_share, "correct": ok,
                 "guitar_corr": row["guitar"], "best": best})
    print(f"{tid}: guitars={n_gtr} total_inst={n_total} "
          f"guitar_energy={100*gtr_share:5.1f}% corr={row['guitar']:.3f} "
          f"{'OK' if ok else 'MISS->'+best}", flush=True)
    done += 1

print()
if rows:
    for label, lo, hi in (("1 guitar", 1, 1), ("2 guitars", 2, 2),
                          ("3+ guitars", 3, 99)):
        sub = [r for r in rows if lo <= r["n_guitars"] <= hi]
        if sub:
            ok = sum(1 for r in sub if r["correct"])
            print(f"{label:12s}: {ok}/{len(sub)} correct")
    print()
    for label, lo, hi in (("<30%", 0, 0.30), ("30-60%", 0.30, 0.60),
                          (">60%", 0.60, 2.0)):
        sub = [r for r in rows if lo <= r["guitar_share"] < hi]
        if sub:
            ok = sum(1 for r in sub if r["correct"])
            print(f"guitar energy {label:8s}: {ok}/{len(sub)} correct")

out = Path(r"..\lingpu-re\out\guitar_multiplicity.json")
out.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
print("report:", out.resolve())