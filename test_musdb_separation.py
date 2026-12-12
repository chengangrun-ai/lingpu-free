"""Authoritative separation test using MUSDB18-HQ ground-truth stems.

MUSDB18-HQ ships, for each real recording, the official mixture and its separately
recorded stems (vocals / drums / bass / other). That is exactly the material needed
to answer "does the separator put each instrument in the right stem".
"""
from __future__ import annotations
import io
import json
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf

sys.path.insert(0, ".")

PQ = Path(r"tests\_tmp\musdb\train-00001.parquet")
OUT = Path(r"tests\_tmp\musdb\work")
OUT.mkdir(parents=True, exist_ok=True)

table = pq.read_table(PQ)
d = table.to_pydict()
rows = {}
for path, inst, audio in zip(d["path"], d["instrument"], d["audio"]):
    rows[inst] = {"path": path, "bytes": audio["bytes"]}
print("stems present:", sorted(rows))

for inst, r in rows.items():
    p = OUT / f"gt_{inst}.wav"
    if not p.exists():
        p.write_bytes(r["bytes"])
    print(f"  {inst:8s} -> {p.name} {p.stat().st_size/1e6:.1f}MB")

# Read each ground-truth stem exactly as stored.
gt = {}
for inst in rows:
    y, sr = sf.read(str(OUT / f"gt_{inst}.wav"), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    gt[inst] = (y, sr)
    print(f"{inst:8s}: {len(y)/sr:.1f}s sr={sr} rms={float(np.sqrt(np.mean(y**2))):.5f}")

sr = gt["mixture"][1]
mix = gt["mixture"][0]
print(f"\nmixture: {len(mix)/sr:.1f}s")

# Run the separator on the mixture only.
mix_path = OUT / "mixture.wav"
sf.write(str(mix_path), mix, sr)
import subprocess  # noqa: E402

print("\nrunning htdemucs_6s on the real mixture ...")
res = subprocess.run(
    [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
     "-o", str(OUT / "sep"), str(mix_path)],
    capture_output=True, text=True, timeout=3600)
print("returncode:", res.returncode)
if res.returncode != 0:
    print(res.stderr[-1000:])
    sys.exit(1)

sep_dir = OUT / "sep" / "htdemucs_6s" / "mixture"
sep = {}
for s in ("vocals", "drums", "bass", "other", "piano", "guitar"):
    p = sep_dir / f"{s}.wav"
    if not p.is_file():
        continue
    y, _ = sf.read(str(p), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    sep[s] = y
print("separated:", {k: round(len(v)/sr, 1) for k, v in sep.items()})


def ncc(a, b):
    n = min(len(a), len(b))
    a = a[:n] - a[:n].mean()
    b = b[:n] - b[:n].mean()
    d = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / d) if d else 0.0


print()
print("correlation of each GROUND-TRUTH stem against each separated output")
print(f"{'truth':8s} " + " ".join(f"{s:>8s}" for s in sep) + "   best")
EXPECT = {"vocals": "vocals", "drums": "drums", "bass": "bass", "other": "other"}
matrix, ok = {}, 0
for truth_name in ("vocals", "drums", "bass", "other"):
    if truth_name not in gt:
        continue
    row = {s: ncc(gt[truth_name][0], sep[s]) for s in sep}
    matrix[truth_name] = row
    best = max(row.items(), key=lambda kv: kv[1])
    hit = best[0] == EXPECT[truth_name]
    ok += hit
    print(f"{truth_name:8s} " + " ".join(f"{row[s]:8.4f}" for s in sep) +
          f"   {best[0]} {'OK' if hit else 'MISMATCH'}")

print()
print(f"RESULT: {ok}/4 official stems land on their matching separated stem")

# Reconstruction check.
recon = np.zeros_like(mix)
for s in ("vocals", "drums", "bass", "other", "piano", "guitar"):
    if s in sep:
        n = min(len(recon), len(sep[s]))
        recon[:n] += sep[s][:n]
print(f"reconstruction correlation with mixture: {ncc(mix, recon):.4f}")

out = Path(r"..\lingpu-re\out\musdb_separation_test.json")
out.write_text(json.dumps({
    "source": "MUSDB18-HQ (danjacobellis/musdb18HQ parquet shard)",
    "note": "Real recording with official separately recorded stems.",
    "matrix": matrix, "matches": ok, "total": 4,
    "reconstruction_correlation": ncc(mix, recon),
}, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nreport:", out.resolve())