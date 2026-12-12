"""Does demucs --shifts improve the weak-guitar cases?

Guitar fails when it carries little energy in the mix. Demucs supports test-time
augmentation (--shifts N) which averages several shifted passes and usually raises
separation quality at the cost of speed. This measures whether it rescues the
guitar cases that currently fail.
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
OUT = Path(r"tests\_tmp\slakh\shifts")
OUT.mkdir(parents=True, exist_ok=True)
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
    dd = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / dd) if dd else 0.0


# Pick the tracks where guitar failed AND its energy was low.
prev = json.loads(Path(r"..\lingpu-re\out\guitar_multiplicity.json").read_text(encoding="utf-8"))
fails = [r for r in prev["rows"] if not r["correct"] and r["guitar_share"] < 0.05]
print(f"low-energy guitar failures to retry: {len(fails)}")

results = []
for f in fails[:4]:
    tid = f["track"]
    # find the song dir matching this track id
    d = next((k for k in songs if tid in k), None)
    if not d:
        continue
    insts = songs[d]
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

    work = OUT / tid
    work.mkdir(parents=True, exist_ok=True)
    wav = work / "mix.wav"
    sf.write(str(wav), mix, SR)
    real = np.sum([s["y"][:ln] for s in stems if s["class"] == "Guitar"], axis=0)

    row = {"track": tid, "guitar_share": f["guitar_share"]}
    for shifts in (0, 5):
        out_dir = work / f"sh{shifts}"
        if out_dir.exists():
            import shutil
            shutil.rmtree(out_dir)
        cmd = [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
               "-o", str(out_dir), str(wav)]
        if shifts:
            cmd += ["--shifts", str(shifts)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=7200)
        if r.returncode != 0:
            row[f"sh{shifts}"] = None
            continue
        gp = out_dir / "htdemucs_6s" / "mix" / "guitar.wav"
        if not gp.is_file():
            row[f"sh{shifts}"] = None
            continue
        gy = load_bytes(gp.read_bytes())
        row[f"sh{shifts}"] = round(ncc(real, gy), 4)
        print(f"{tid} shifts={shifts}: guitar corr={row[f'sh{shifts}']:.4f}", flush=True)
    results.append(row)

print()
print("| 曲目 | 吉他能量 | shifts=0 | shifts=5 | 改善 |")
print("|---|---|---|---|---|")
for r in results:
    a = r.get("sh0")
    b = r.get("sh5")
    delta = f"{b-a:+.3f}" if (a is not None and b is not None) else "n/a"
    print(f"| {r['track'][:12]} | {100*r['guitar_share']:.1f}% | "
          f"{a if a is not None else 'n/a'} | {b if b is not None else 'n/a'} | {delta} |")

valid = [(r["sh0"], r["sh5"]) for r in results
         if r.get("sh0") is not None and r.get("sh5") is not None]
if valid:
    m0 = np.mean([v[0] for v in valid])
    m5 = np.mean([v[1] for v in valid])
    print()
    print(f"mean correlation: shifts=0 -> {m0:.4f}   shifts=5 -> {m5:.4f}   "
          f"delta {m5-m0:+.4f}")
    improved = sum(1 for a, b in valid if b > a + 0.02)
    print(f"improved tracks: {improved}/{len(valid)}")

out = Path(r"..\lingpu-re\out\shifts_test.json")
out.write_text(json.dumps({"results": results}, ensure_ascii=False, indent=2),
               encoding="utf-8")
print("report:", out.resolve())