"""Extend the MUSDB separation test to every complete track across both shards.

The 7/8 result came from 2 tracks. Running all complete tracks available locally
shows whether that figure is stable or a lucky draw.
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

SHARDS = [Path(r"tests\_tmp\musdb\train-00001.parquet"),
          Path(r"tests\_tmp\musdb\train-00002.parquet")]
OUT = Path(r"tests\_tmp\musdb\batch")
OUT.mkdir(parents=True, exist_ok=True)
NEEDED = {"mixture", "vocals", "drums", "bass", "other"}


def split_tracks(pq_path):
    t = pq.read_table(pq_path).to_pydict()
    tracks, cur = [], {}
    for inst, audio in zip(t["instrument"], t["audio"]):
        if inst == "mixture" and cur:
            tracks.append(cur)
            cur = {}
        cur[inst] = audio["bytes"]
    if cur:
        tracks.append(cur)
    return tracks


def ncc(a, b):
    n = min(len(a), len(b))
    a = a[:n] - a[:n].mean()
    b = b[:n] - b[:n].mean()
    d = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / d) if d else 0.0


results = []
for si, shard in enumerate(SHARDS):
    if not shard.is_file():
        continue
    for ti, tr in enumerate(split_tracks(shard)):
        if not NEEDED <= set(tr):
            continue
        infos = {k: sf.info(io.BytesIO(tr[k])) for k in NEEDED}
        frames = {i.frames for i in infos.values()}
        if len(frames) != 1:
            print(f"shard{si} track{ti}: inconsistent lengths, skip")
            continue

        d = OUT / f"s{si}t{ti}"
        d.mkdir(parents=True, exist_ok=True)
        for k in NEEDED:
            (d / f"{k}.wav").write_bytes(tr[k])

        def read(name):
            y, sr = sf.read(str(d / f"{name}.wav"), always_2d=False, dtype="float32")
            y = np.asarray(y, dtype=np.float32)
            if y.ndim > 1:
                y = y.mean(axis=1)
            return y, sr

        mix, sr = read("mixture")
        gt = {k: read(k)[0] for k in ("vocals", "drums", "bass", "other")}
        dur = len(mix) / sr
        print(f"\n=== shard{si} track{ti} ({dur:.0f}s) ===", flush=True)

        res = subprocess.run(
            [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
             "-o", str(d / "sep"), str(d / "mixture.wav")],
            capture_output=True, text=True, timeout=7200)
        if res.returncode != 0:
            print("  demucs failed:", res.stderr[-300:])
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

        matrix, ok = {}, 0
        for truth in ("vocals", "drums", "bass", "other"):
            row = {s: ncc(gt[truth], sep[s]) for s in sep}
            matrix[truth] = row
            best = max(row.items(), key=lambda kv: kv[1])
            hit = best[0] == truth
            ok += hit
            flag = "OK" if hit else "MISMATCH"
            print(f"  {truth:7s} -> {best[0]:7s} {best[1]:.3f}  {flag}   "
                  f"(diag {row[truth]:.3f})", flush=True)
        print(f"  -> {ok}/4", flush=True)
        results.append({"shard": si, "track": ti, "seconds": dur,
                        "matrix": matrix, "matches": ok})

tot = sum(r["matches"] for r in results)
poss = 4 * len(results)
print()
print(f"TOTAL: {tot}/{poss} across {len(results)} real tracks")

out = Path(r"..\lingpu-re\out\musdb_batch.json")
out.write_text(json.dumps({"results": results, "total_matches": tot,
                           "total_possible": poss,
                           "per_track": [f"{r['matches']}/4" for r in results]},
                          ensure_ascii=False, indent=2), encoding="utf-8")
print("report:", out.resolve())