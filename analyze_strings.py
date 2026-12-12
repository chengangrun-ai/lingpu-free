"""What does our 'other' stem actually contain, and does it overlap the site's strings?

Recovered 0.163 means most site string notes are not found in our `other`. Two
possibilities: our `other` does not hold the strings, or our notes are there but
time-pitch don't line up. Check per-段 to see which.
"""
from __future__ import annotations
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")
SEP = Path(r"C:\Cami chan\dsh工作塔台\lingpu-free\tests\_tmp\demucs_6s_real\htdemucs_6s\compare_song")
PPQ = 480

orig = json.loads((OUT / "original_song_result.json").read_text(encoding="utf-8"))
local = json.loads((OUT / "local_project_snapshot.json").read_text(encoding="utf-8"))
BPM_O = float(orig["bpm"])
BPM_L = float(local.get("bpm") or 76)
OFFSET = 2.5


def site_events(name):
    tr = next((t for t in orig["tracks"] if t["instrument"] == name), None)
    if not tr:
        return []
    ns = json.loads(tr.get("notesJson") or "[]")
    return [{"pitch": int(n["pitch"]),
             "sec": n["startTick"] / PPQ * 60 / BPM_O} for n in ns]


def local_events(name):
    tr = next((t for t in local["tracks"] if t["instrument"] == name), None)
    if not tr:
        return []
    out = []
    for n in tr["notes"]:
        sec = (n["startTick"] / PPQ * 60 / BPM_L) if "startTick" in n \
            else (float(n["start"]) * 60 / BPM_L)
        out.append({"pitch": int(n["pitch"]), "sec": sec})
    return out


site_str = site_events("弦乐")
our_other = local_events("其他")
our_gtr = local_events("吉他")
print(f"site 弦乐: {len(site_str)} notes")
print(f"our 其他: {len(our_other)} notes, our 吉他: {len(our_gtr)} notes")

# Split the song into 30s blocks and check recall per block.
print()
print(f"{'window':>12s} {'site n':>7s} {'ours n':>7s} {'hits':>6s} {'recall':>7s}")
rows = []
for lo in range(0, 210, 30):
    hi = lo + 30
    sev = [e for e in site_str if lo <= e["sec"] < hi]
    if not sev:
        continue
    lev = [{"pitch": e["pitch"], "sec": e["sec"] + OFFSET}
           for e in our_other if lo <= e["sec"] + OFFSET < hi]
    byp = defaultdict(list)
    for e in lev:
        byp[e["pitch"]].append(e["sec"])
    used = defaultdict(set)
    hit = 0
    for e in sev:
        best, bd = None, 0.16
        for i, t in enumerate(byp.get(e["pitch"], ())):
            if i in used[e["pitch"]]:
                continue
            d = abs(t - e["sec"])
            if d < bd:
                best, bd = i, d
        if best is not None:
            used[e["pitch"]].add(best)
            hit += 1
    rows.append({"lo": lo, "hi": hi, "site": len(sev), "ours": len(lev),
                 "hits": hit, "recall": hit / len(sev)})
    print(f"{lo:5d}-{hi:5d}s {len(sev):7d} {len(lev):7d} {hit:6d} {hit/len(sev):7.3f}")

# Stem energy per block to explain the pattern.
print()
print("stem RMS per 30s block (other / guitar / piano):")
names = ("other", "guitar", "piano")
audio = {}
for n in names:
    p = SEP / f"{n}.wav"
    y, sr = sf.read(str(p), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    audio[n] = (y, sr)

print(f"{'window':>12s} " + " ".join(f"{n:>8s}" for n in names))
for lo in range(0, 210, 30):
    hi = lo + 30
    vals = []
    for n in names:
        y, sr = audio[n]
        a, b = int(lo * sr), int(min(hi, len(y) / sr) * sr)
        vals.append(float(np.sqrt(np.mean(y[a:b] ** 2))) if b > a else 0.0)
    print(f"{lo:5d}-{hi:5d}s " + " ".join(f"{v:8.5f}" for v in vals))

(OUT / "strings_block_analysis.json").write_text(
    json.dumps({"blocks": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("report:", OUT / "strings_block_analysis.json")