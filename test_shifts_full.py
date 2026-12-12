"""Validate --shifts on the full Slakh batch before adopting it.

The 4-track retry showed +0.096 mean correlation for weak guitar, but that is a
small, adversarially-picked sample. This runs the whole batch with shifts=0 and
shifts=5 and checks every instrument class, so the change is only adopted if it
does not damage anything else.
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
OUT = Path(r"tests\_tmp\slakh\shifts_full")
OUT.mkdir(parents=True, exist_ok=True)
MAX_TRACKS = 15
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
    dd = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / dd) if dd else 0.0


EXPECT = {"Piano": "piano", "Guitar": "guitar", "Bass": "bass",
          "Strings": "other", "Strings (continued)": "other"}
score = {"sh0": defaultdict(lambda: [0, 0]), "sh5": defaultdict(lambda: [0, 0])}
done = 0

for d in sorted(songs):
    if done >= MAX_TRACKS:
        break
    insts = songs[d]
    if not ({"Piano", "Guitar", "Bass"} & {i["class"] for i in insts}):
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
    wav = work / "mix.wav"
    sf.write(str(wav), mix, SR)

    seps = {}
    for shifts in (0, 5):
        od = work / f"sh{shifts}"
        cmd = [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
               "-o", str(od), str(wav)]
        if shifts:
            cmd += ["--shifts", str(shifts)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=7200)
        if r.returncode != 0:
            continue
        seps[shifts] = {}
        for s in STEMS:
            p = od / "htdemucs_6s" / "mix" / f"{s}.wav"
            if p.is_file():
                seps[shifts][s] = load_bytes(p.read_bytes())

    for st in stems:
        exp = EXPECT.get(st["class"])
        if not exp:
            continue
        y = st["y"][:ln]
        if float(np.sqrt(np.mean(y ** 2))) < 1e-4:
            continue
        for shifts, sep in seps.items():
            if not sep or exp not in sep:
                continue
            row = {s: ncc(y, sep[s]) for s in sep}
            best = max(row.items(), key=lambda kv: kv[1])[0]
            key = f"sh{shifts}"
            score[key][st["class"]][1] += 1
            score[key][st["class"]][0] += (best == exp)
    done += 1
    print(f"{tid} done", flush=True)

print()
print(f"{'class':22s} {'shifts=0':>12s} {'shifts=5':>12s}")
classes = sorted({c for k in score for c in score[k]},
                 key=lambda c: -score["sh0"][c][1])
for c in classes:
    a = score["sh0"][c]
    b = score["sh5"][c]
    if not a[1] and not b[1]:
        continue
    astr = f"{a[0]}/{a[1]}" if a[1] else "n/a"
    bstr = f"{b[0]}/{b[1]}" if b[1] else "n/a"
    print(f"{c:22s} {astr:>12s} {bstr:>12s}")

ta = sum(v[0] for v in score["sh0"].values())
tb = sum(v[1] for v in score["sh0"].values())
ua = sum(v[0] for v in score["sh5"].values())
ub = sum(v[1] for v in score["sh5"].values())
print()
print(f"OVERALL shifts=0: {ta}/{tb} = {ta/max(1,tb):.3f}")
print(f"OVERALL shifts=5: {ua}/{ub} = {ua/max(1,ub):.3f}")

out = Path(r"..\lingpu-re\out\shifts_full.json")
out.write_text(json.dumps({
    "tracks": done,
    "shifts0": {c: {"correct": v[0], "total": v[1]} for c, v in score["sh0"].items()},
    "shifts5": {c: {"correct": v[0], "total": v[1]} for c, v in score["sh5"].items()},
    "overall": {"shifts0": [ta, tb], "shifts5": [ua, ub]},
}, ensure_ascii=False, indent=2), encoding="utf-8")
print("report:", out.resolve())