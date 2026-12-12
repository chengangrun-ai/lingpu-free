"""Are the site's string notes present in our 'other' at a different pitch or time?

The other stem has real energy yet recall stays near 0.16. Test pitch transposition
and larger timing tolerance separately to see which dimension is failing.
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


def site_events(name):
    tr = next((t for t in orig["tracks"] if t["instrument"] == name), None)
    ns = json.loads(tr.get("notesJson") or "[]") if tr else []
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


sev = site_events("弦乐")
lev = local_events("其他")
print(f"site 弦乐 {len(sev)}, our 其他 {len(lev)}")

P = Counter(e["pitch"] for e in sev)
Q = Counter(e["pitch"] for e in lev)
print("\npitch histograms (top 10):")
print("  site:", P.most_common(10))
print("  ours:", Q.most_common(10))
sp = np.median([e["pitch"] for e in sev])
op = np.median([e["pitch"] for e in lev])
print(f"  median pitch: site {sp:.0f}  ours {op:.0f}  diff {sp-op:+.0f}")


def match(a, b, tol, offset, transpose=0):
    byp = defaultdict(list)
    for e in b:
        byp[e["pitch"] + transpose].append(e["sec"] + offset)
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


print("\npitch transposition test (tol 0.15s, offset +2.5s):")
for tr in (-24, -12, -7, -5, -3, 0, 3, 5, 7, 12, 24):
    h = match(sev, lev, 0.15, 2.5, tr)
    print(f"  transpose {tr:+3d}: hits {h:3d}  recall {h/len(sev):.3f}")

print("\ntolerance test (offset +2.5s, no transposition):")
for tol in (0.15, 0.3, 0.5, 1.0, 2.0):
    h = match(sev, lev, tol, 2.5, 0)
    print(f"  tol {tol:.2f}s: hits {h:3d}  recall {h/len(sev):.3f}")

print("\noffset sweep at tol 0.6s (no transposition):")
best = (0, 0.0)
for off in np.arange(-6, 6.01, 0.25):
    h = match(sev, lev, 0.6, float(off), 0)
    if h > best[0]:
        best = (h, float(off))
print(f"  best {best[0]} hits at offset {best[1]:+.2f}s  recall {best[0]/len(sev):.3f}")

# Combine other+guitar, since strings may be split across both.
lev2 = lev + local_events("吉他")
print("\nusing other+guitar combined:")
for tol in (0.15, 0.3, 0.6):
    h = match(sev, lev2, tol, 2.5, 0)
    print(f"  tol {tol:.2f}s: hits {h:3d}  recall {h/len(sev):.3f}")

res = {"site_notes": len(sev), "our_notes": len(lev),
       "median_pitch_site": float(sp), "median_pitch_ours": float(op)}
(OUT / "strings_pitch_time_diag.json").write_text(
    json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nreport:", OUT / "strings_pitch_time_diag.json")