"""Slakh fine-grain test with per-instrument statistics over more tracks.

The first run measured 8 short tracks. This one runs every usable track in the
shard (capped for time) and reports accuracy per instrument class, which is the
number that matters: does the model place a piano in the piano stem?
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

sys.path.insert(0, ".")

PQ = Path(r"tests\_tmp\slakh\test-00001.parquet")
OUT = Path(r"tests\_tmp\slakh\batch")
OUT.mkdir(parents=True, exist_ok=True)
MAX_TRACKS = 25
SEG_SECONDS = 20.0

t = pq.read_table(PQ).to_pydict()
songs = defaultdict(list)
for audio, cls, d in zip(t["audio"], t["inst_class"], t["audio_dir"]):
    songs[d].append({"bytes": audio["bytes"], "class": cls})
print(f"available songs: {len(songs)}")


def load_bytes(b):
    y, sr = sf.read(io.BytesIO(b), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    return y, sr


def ncc(a, b):
    n = min(len(a), len(b))
    a = a[:n] - a[:n].mean()
    b = b[:n] - b[:n].mean()
    dd = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / dd) if dd else 0.0


CLASS_TO_EXPECT = {"Piano": "piano", "Guitar": "guitar", "Bass": "bass",
                   "Strings": "other", "Strings (continued)": "other"}

per_class = defaultdict(lambda: {"ok": 0, "total": 0, "rms_ok": 0.0, "rms_bad": 0.0})
track_rows = []
done = 0

for d in sorted(songs):
    if done >= MAX_TRACKS:
        break
    insts = songs[d]
    classes = {i["class"] for i in insts}
    if not ({"Piano", "Guitar", "Bass"} & classes):
        continue

    stems = []
    for i in insts:
        y, sr = load_bytes(i["bytes"])
        stems.append({**i, "y": y, "sr": sr})
    if not stems:
        continue
    sr = stems[0]["sr"]
    ln = min(int(SEG_SECONDS * sr), *(len(s["y"]) for s in stems))
    if ln < sr:
        continue

    mix = np.zeros(ln, dtype=np.float32)
    for s in stems:
        mix += s["y"][:ln]
    peak = float(np.max(np.abs(mix))) or 1.0
    if peak > 1.0:
        mix = mix / peak

    tid = Path(d).name
    work = OUT / tid
    work.mkdir(parents=True, exist_ok=True)
    mix_path = work / "mix.wav"
    sf.write(str(mix_path), mix, sr)

    res = subprocess.run(
        [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
         "-o", str(work / "sep"), str(mix_path)],
        capture_output=True, text=True, timeout=3600)
    if res.returncode != 0:
        continue
    sep_dir = work / "sep" / "htdemucs_6s" / "mix"
    sep = {}
    for s in ("vocals", "drums", "bass", "other", "piano", "guitar"):
        p = sep_dir / f"{s}.wav"
        if p.is_file():
            y, _ = sf.read(str(p), always_2d=False, dtype="float32")
            y = np.asarray(y, dtype=np.float32)
            if y.ndim > 1:
                y = y.mean(axis=1)
            sep[s] = y[:ln] if len(y) >= ln else np.pad(y, (0, ln - len(y)))
    if not sep:
        continue

    tok = ttot = 0
    for st in stems:
        exp = CLASS_TO_EXPECT.get(st["class"])
        if exp is None:
            continue
        y = st["y"][:ln]
        e = float(np.sqrt(np.mean(y ** 2)))
        if e < 1e-4:
            continue
        row = {s: ncc(y, sep[s]) for s in sep}
        best = max(row.items(), key=lambda kv: kv[1])
        hit = best[0] == exp
        per_class[st["class"]]["total"] += 1
        per_class[st["class"]]["ok"] += hit
        per_class[st["class"]]["rms_" + ("ok" if hit else "bad")] += e
        tok += hit
        ttot += 1
    if ttot:
        track_rows.append({"track": tid, "ok": tok, "total": ttot})
        print(f"{tid}: {tok}/{ttot}", flush=True)
    done += 1

print()
print("per instrument class:")
print(f"{'class':22s} {'correct':>8s} {'total':>6s} {'accuracy':>9s}")
for cls, v in sorted(per_class.items(), key=lambda kv: -kv[1]["total"]):
    if v["total"]:
        print(f"{cls:22s} {v['ok']:8d} {v['total']:6d} {v['ok']/v['total']:9.3f}")

tot_ok = sum(v["ok"] for v in per_class.values())
tot = sum(v["total"] for v in per_class.values())
print()
print(f"OVERALL: {tot_ok}/{tot} = {tot_ok/max(1,tot):.3f} across {len(track_rows)} tracks")

out = Path(r"..\lingpu-re\out\slakh_batch.json")
out.write_text(json.dumps({
    "source": "Slakh2100 test shard",
    "tracks_evaluated": len(track_rows),
    "overall": {"correct": tot_ok, "total": tot,
                "accuracy": tot_ok / max(1, tot)},
    "per_class": {k: {"correct": v["ok"], "total": v["total"]}
                  for k, v in per_class.items()},
    "per_track": track_rows,
}, ensure_ascii=False, indent=2), encoding="utf-8")
print("report:", out.resolve())