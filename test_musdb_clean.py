"""MUSDB separation test, with the dataset rows grouped into complete tracks.

The first attempt keyed rows by their bare filename (bass.wav, vocals.wav ...),
which repeats across every track in the shard, so stems from different songs were
concatenated together. Here rows are grouped by position and only tracks that
contain a mixture plus all four official stems are used.
"""
from __future__ import annotations
import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf

sys.path.insert(0, ".")

PQ = Path(r"tests\_tmp\musdb\train-00001.parquet")
OUT = Path(r"tests\_tmp\musdb\clean")
OUT.mkdir(parents=True, exist_ok=True)

t = pq.read_table(PQ).to_pydict()
print(f"rows: {len(t['path'])}")

# Group consecutive rows into tracks: a new track starts when 'mixture' reappears.
tracks, cur = [], {}
for inst, audio in zip(t["instrument"], t["audio"]):
    if inst == "mixture" and cur:
        tracks.append(cur)
        cur = {}
    cur[inst] = audio["bytes"]
if cur:
    tracks.append(cur)
print(f"tracks found: {len(tracks)}")
for i, tr in enumerate(tracks):
    lens = {}
    for k, b in tr.items():
        info = sf.info(io.BytesIO(b))
        lens[k] = round(info.frames / info.samplerate, 1)
    print(f"  track {i}: {sorted(tr)} lengths={lens}")

needed = {"mixture", "vocals", "drums", "bass", "other"}
usable = [i for i, tr in enumerate(tracks) if needed <= set(tr)]
print(f"tracks with mixture + 4 stems: {usable}")
if not usable:
    sys.exit("no complete track in this shard")

all_results = []
for ti in usable:
    tr = tracks[ti]
    # All rows of one track must be the same length; otherwise it is not a set.
    infos = {k: sf.info(io.BytesIO(v)) for k, v in tr.items() if k in needed}
    frames = {i.frames for i in infos.values()}
    if len(frames) != 1:
        print(f"  track {ti}: inconsistent lengths {frames}, skipping")
        continue

    d = OUT / f"track{ti}"
    d.mkdir(parents=True, exist_ok=True)
    for k in needed:
        (d / f"{k}.wav").write_bytes(tr[k])

    def read(name):
        y, sr = sf.read(str(d / f"{name}.wav"), always_2d=False, dtype="float32")
        y = np.asarray(y, dtype=np.float32)
        if y.ndim > 1:
            y = y.mean(axis=1)
        return y, sr

    mix, sr = read("mixture")
    gt = {k: read(k)[0] for k in ("vocals", "drums", "bass", "other")}
    print(f"\n=== track {ti}: {len(mix)/sr:.1f}s ===")
    for k, v in gt.items():
        print(f"   gt {k:7s} rms={float(np.sqrt(np.mean(v**2))):.5f}")

    res = subprocess.run(
        [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
         "-o", str(d / "sep"), str(d / "mixture.wav")],
        capture_output=True, text=True, timeout=3600)
    if res.returncode != 0:
        print("  demucs failed:", res.stderr[-400:])
        continue
    sep_dir = d / "sep" / "htdemucs_6s" / "mixture"
    sep = {}
    for s in ("vocals", "drums", "bass", "other", "piano", "guitar"):
        p = sep_dir / f"{s}.wav"
        if p.is_file():
            y, _ = sf.read(str(p), always_2d=False, dtype="float32")
            y = np.asarray(y, dtype=np.float32)
            if y.ndim > 1:
                y = y.mean(axis=1)
            sep[s] = y

    def ncc(a, b):
        n = min(len(a), len(b))
        a = a[:n] - a[:n].mean()
        b = b[:n] - b[:n].mean()
        dd = np.linalg.norm(a) * np.linalg.norm(b)
        return float(np.dot(a, b) / dd) if dd else 0.0

    print(f"   {'truth':8s} " + " ".join(f"{s:>8s}" for s in sep) + "   best")
    matrix, ok = {}, 0
    for truth_name in ("vocals", "drums", "bass", "other"):
        row = {s: ncc(gt[truth_name], sep[s]) for s in sep}
        matrix[truth_name] = row
        best = max(row.items(), key=lambda kv: kv[1])
        hit = best[0] == truth_name
        ok += hit
        print(f"   {truth_name:8s} " + " ".join(f"{row[s]:8.4f}" for s in sep) +
              f"   {best[0]} {'OK' if hit else 'MISMATCH'}")
    print(f"   -> {ok}/4")
    all_results.append({"track": ti, "seconds": len(mix) / sr,
                        "matrix": matrix, "matches": ok})

out = Path(r"..\lingpu-re\out\musdb_separation_clean.json")
out.write_text(json.dumps({
    "source": "MUSDB18-HQ parquet (grouped by track, not by filename)",
    "results": all_results,
    "total_matches": sum(r["matches"] for r in all_results),
    "total_possible": 4 * len(all_results),
}, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print(f"TOTAL: {sum(r['matches'] for r in all_results)}/{4*len(all_results)} "
      f"official stems matched across {len(all_results)} real tracks")
print("report:", out.resolve())