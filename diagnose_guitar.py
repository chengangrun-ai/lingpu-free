"""Why does guitar land on the right stem only half the time?

For every guitar stem in the Slakh batch, record which separated stem scored
highest. The confusion pattern decides the fix: if guitar audio goes to `piano`,
the stems themselves are unclear; if guitar audio goes to `other`, the fine split
is too coarse.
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
OUT = Path(r"tests\_tmp\slakh\confusion")
OUT.mkdir(parents=True, exist_ok=True)
MAX_TRACKS = 18
SEG = 20.0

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


def ncc(a, b):
    n = min(len(a), len(b))
    a = a[:n] - a[:n].mean()
    b = b[:n] - b[:n].mean()
    dd = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / dd) if dd else 0.0


EXPECT = {"Piano": "piano", "Guitar": "guitar", "Bass": "bass",
          "Strings": "other", "Strings (continued)": "other"}

confusion = defaultdict(Counter)
band = defaultdict(lambda: {"low": [], "high": []})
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
    sep = {}
    for s in ("vocals", "drums", "bass", "other", "piano", "guitar"):
        p = sd / f"{s}.wav"
        if p.is_file():
            y, _ = sf.read(str(p), always_2d=False, dtype="float32")
            y = np.asarray(y, dtype=np.float32)
            if y.ndim > 1:
                y = y.mean(axis=1)
            sep[s] = y[:ln] if len(y) >= ln else np.pad(y, (0, ln - len(y)))
    if not sep:
        continue

    for st in stems:
        exp = EXPECT.get(st["class"])
        if not exp:
            continue
        y = st["y"][:ln]
        e = float(np.sqrt(np.mean(y ** 2)))
        if e < 1e-4:
            continue
        row = {s: ncc(y, sep[s]) for s in sep}
        best = max(row.items(), key=lambda kv: kv[1])[0]
        confusion[st["class"]][best] += 1
        # Record how clearly it matched its own stem.
        band[st["class"]]["low" if row[exp] < 0.3 else "high"].append(round(row[exp], 3))
    done += 1

print(f"tracks used: {done}")
print()
print("confusion (truth class -> which stem scored highest):")
for cls in ("Guitar", "Piano", "Bass", "Strings", "Strings (continued)"):
    if not confusion[cls]:
        continue
    c = confusion[cls]
    tot = sum(c.values())
    ok = c.get(EXPECT[cls], 0)
    parts = ", ".join(f"{k}:{v}" for k, v in c.most_common())
    print(f"  {cls:20s} {ok}/{tot} correct   {parts}")

print()
print("how strongly does a guitar stem correlate with the guitar separation?")
g = band["Guitar"]
print(f"  below 0.30: {len(g['low'])}   values={sorted(g['low'])[:12]}")
print(f"  at/above 0.30: {len(g['high'])}   values={sorted(g['high'])[:12]}")

out = Path(r"..\lingpu-re\out\slakh_confusion.json")
out.write_text(json.dumps({
    "tracks": done,
    "confusion": {k: dict(v) for k, v in confusion.items()},
    "guitar_self_correlation": {"below_0.30": len(g["low"]),
                                "at_or_above_0.30": len(g["high"])},
}, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nreport:", out.resolve())