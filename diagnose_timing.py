"""Why is pitch-class similarity high but note matching near zero?

High pitch-class agreement with near-zero note hits means the right notes are being
produced at the wrong times, or the two sides use different time origins. This
tests a global time offset, which is the simplest explanation and is measurable.
"""
from __future__ import annotations
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")
PPQ = 480

orig = json.loads((OUT / "original_song_result.json").read_text(encoding="utf-8"))
local = json.loads((OUT / "local_project_snapshot.json").read_text(encoding="utf-8"))
BPM_O = float(orig["bpm"])
BPM_L = float(local.get("bpm") or 76)


def site_events(track):
    ns = json.loads(track.get("notesJson") or "[]")
    return [{"pitch": int(n["pitch"]),
             "sec": n["startTick"] / PPQ * 60 / BPM_O} for n in ns]


def local_events(track):
    out = []
    for n in track["notes"]:
        if "startTick" in n:
            out.append({"pitch": int(n["pitch"]),
                        "sec": n["startTick"] / PPQ * 60 / BPM_L})
        else:
            out.append({"pitch": int(n["pitch"]),
                        "sec": float(n["start"]) * 60 / BPM_L})
    return out


site = {t["instrument"]: site_events(t) for t in orig["tracks"]}
ours = {t["instrument"]: local_events(t) for t in local["tracks"]}

print("tempo: site", BPM_O, "ours", BPM_L)
for k in ("钢琴", "贝斯", "鼓", "弦乐"):
    if k in site:
        s = [e["sec"] for e in site[k]]
        print(f"site {k}: span {min(s):.1f}-{max(s):.1f}s  n={len(s)}")
for k in ("鼓", "贝斯", "吉他", "钢琴", "其他"):
    if k in ours:
        s = [e["sec"] for e in ours[k]]
        print(f"ours {k}: span {min(s):.1f}-{max(s):.1f}s  n={len(s)}")


def match(a, b, tol, offset=0.0):
    byp = defaultdict(list)
    for e in b:
        byp[e["pitch"]].append(e["sec"] + offset)
    for v in byp.values():
        v.sort()
    used = defaultdict(set)
    hit = 0
    for e in a:
        best, bd = None, tol + 1
        for i, t in enumerate(byp.get(e["pitch"], ())):
            if i in used[e["pitch"]]:
                continue
            d = abs(t - e["sec"])
            if d < bd:
                best, bd = i, d
            if t > e["sec"] + tol:
                break
        if best is not None and bd <= tol:
            used[e["pitch"]].add(best)
            hit += 1
    return hit


print()
print("piano: sweep a global offset to see if timing explains the low hit rate")
a = site["钢琴"]
b = ours["钢琴"]
print(f"{'offset(s)':>10s} {'hits':>6s} {'recall':>8s}")
best = (0, 0.0)
for off in np.arange(-10, 10.01, 0.25):
    h = match(a, b, 0.15, float(off))
    if h > best[0]:
        best = (h, float(off))
    if abs(off - round(off)) < 1e-9 and (int(round(off)) % 2 == 0):
        print(f"{off:10.2f} {h:6d} {h/max(1,len(a)):8.3f}")
print()
print(f"best: {best[0]} hits at offset {best[1]:+.2f}s  "
      f"(recall {best[0]/max(1,len(a)):.3f})")

# Also try without any offset window but a much looser tolerance, to separate
# "wrong time" from "wrong notes".
print()
for tol in (0.15, 0.3, 0.6, 1.0):
    h = match(a, b, tol)
    print(f"tolerance {tol:.2f}s: hits={h} recall={h/max(1,len(a)):.3f}")

out = {"site_bpm": BPM_O, "local_bpm": BPM_L,
       "piano_hits_zero_offset": match(a, b, 0.15),
       "piano_hits_best_offset": {"hits": best[0], "offset_sec": best[1]},
       "tolerance_sweep": {str(t): match(a, b, t) for t in (0.15, 0.3, 0.6, 1.0)},
       "site_piano_span": [min(e["sec"] for e in a), max(e["sec"] for e in a)],
       "our_piano_span": [min(e["sec"] for e in b), max(e["sec"] for e in b)]}
(OUT / "timing_diagnosis.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nreport:", OUT / "timing_diagnosis.json")