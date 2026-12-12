"""Why do bass/drums/strings stay low even after the time offset is corrected?

The site's bass track covers only 152-189s while ours covers the whole song. If
the site only transcribed a short section, scoring over the whole song is
meaningless. This measures what each side actually covers and re-scores within the
overlapping window only.
"""
from __future__ import annotations
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")
PPQ = 480

orig = json.loads((OUT / "original_song_result.json").read_text(encoding="utf-8"))
local = json.loads((OUT / "local_project_snapshot.json").read_text(encoding="utf-8"))
BPM_O = float(orig["bpm"])
BPM_L = float(local.get("bpm") or 76)
OFFSET = 2.5  # site notes are ~2.5s later than ours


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

print("coverage comparison (seconds):")
print(f"{'track':10s} {'site span':>18s} {'ours span':>18s}")
for k in ("钢琴", "贝斯", "鼓", "弦乐"):
    if k in site:
        s = [e["sec"] for e in site[k]]
        print(f"{k:10s} {min(s):7.1f}-{max(s):6.1f}s   ", end="")
        if k in ours:
            o = [e["sec"] for e in ours[k]]
            print(f"{min(o):7.1f}-{max(o):6.1f}s")
        else:
            print("(no matching track)")
print()


def match(a, b, tol, offset):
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


def window(ev, lo, hi):
    return [e for e in ev if lo <= e["sec"] <= hi]


print("re-scoring ONLY inside the site track's own time window (+2.5s alignment)")
print(f"{'site':8s} {'ours':8s} {'window':>16s} {'site n':>7s} {'ours n':>7s} "
      f"{'hits':>6s} {'recall':>7s} {'precision':>10s}")
rows = []
PAIRS = [("钢琴", "钢琴"), ("贝斯", "贝斯"), ("鼓", "鼓"), ("弦乐", "其他")]
for s, c in PAIRS:
    if s not in site or c not in ours:
        continue
    sev = site[s]
    lo, hi = min(e["sec"] for e in sev), max(e["sec"] for e in sev)
    # Our notes are ~2.5s earlier, so the same musical window is [lo-2.5, hi-2.5].
    lev = window(ours[c], lo - OFFSET, hi - OFFSET)
    lev_shifted = [{"pitch": e["pitch"], "sec": e["sec"] + OFFSET} for e in lev]
    h = match(sev, lev_shifted, 0.15, 0.0)
    rec = h / max(1, len(sev))
    prec = h / max(1, len(lev_shifted))
    rows.append({"site": s, "ours": c, "window": [lo, hi], "site_notes": len(sev),
                 "ours_notes": len(lev), "hits": h, "recall": rec,
                 "precision": prec})
    print(f"{s:8s} {c:8s} {lo:6.0f}-{hi:5.0f}s {len(sev):7d} {len(lev):7d} "
          f"{h:6d} {rec:7.3f} {prec:10.3f}")

# How much of the site's bass content exists in our audio at all?
print()
print("interpretation check: does our 'other' or 'guitar' cover what the site calls 弦乐?")
if "弦乐" in site:
    sev = site["弦乐"]
    lo, hi = min(e["sec"] for e in sev), max(e["sec"] for e in sev)
    for cand in ("其他", "吉他", "钢琴"):
        if cand not in ours:
            continue
        lev = window(ours[cand], lo - OFFSET, hi - OFFSET)
        lev = [{"pitch": e["pitch"], "sec": e["sec"] + OFFSET} for e in lev]
        h = match(sev, lev, 0.15, 0.0)
        print(f"  弦乐 vs {cand}: {h}/{len(sev)} = {h/max(1,len(sev)):.3f} "
              f"(precision {h/max(1,len(lev)):.3f})")
    comb = window(ours.get("其他", []) + ours.get("吉他", []), lo - OFFSET, hi - OFFSET)
    comb = [{"pitch": e["pitch"], "sec": e["sec"] + OFFSET} for e in comb]
    h = match(sev, comb, 0.15, 0.0)
    print(f"  弦乐 vs 其他+吉他: {h}/{len(sev)} = {h/max(1,len(sev)):.3f}")

(OUT / "windowed_scores.json").write_text(
    json.dumps({"offset_sec": OFFSET, "rows": rows}, ensure_ascii=False, indent=2),
    encoding="utf-8")
print()
print("report:", OUT / "windowed_scores.json")