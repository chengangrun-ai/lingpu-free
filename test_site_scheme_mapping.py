"""Can our output be mapped onto the original site's 4-track scheme?

The site emits 钢琴/贝斯/鼓/弦乐 for this song. We emit 鼓/贝斯/吉他/钢琴/其他.
Mapping is only honest if the mapped result actually resembles the site's tracks,
so each candidate mapping is scored by pitch-class similarity before being offered.
"""
from __future__ import annotations
import json
from collections import Counter
from pathlib import Path

import numpy as np

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")
PPQ = 480


def load(p):
    return json.loads((OUT / p).read_text(encoding="utf-8"))


orig = load("original_song_result.json")
local = load("local_project_snapshot.json") if (OUT / "local_project_snapshot.json").is_file() else None

# Fall back to reading the live project if no snapshot exists.
if local is None:
    import requests
    r = requests.get("http://127.0.0.1:8849/api/v1/projects/"
                     "2f6bcbdfed174a97ae7e6a95fd8a0815", timeout=120).json()
    local = {"bpm": r.get("bpm"),
             "tracks": [{"instrument": t["instrument"],
                         "notes": json.loads(t.get("notesJson") or "[]")}
                        for t in (r.get("tracks") or []) if not t.get("richDataJson")]}
    (OUT / "local_project_snapshot.json").write_text(
        json.dumps(local, ensure_ascii=False), encoding="utf-8")

BPM_O = float(orig["bpm"])


def site_events(track):
    ns = json.loads(track.get("notesJson") or "[]")
    return [{"pitch": int(n["pitch"]),
             "sec": n["startTick"] / PPQ * 60 / BPM_O} for n in ns]


def local_events(track):
    # Handle both the site's tick format and our beat format.
    bpm = float(local.get("bpm") or 76)
    out = []
    for n in track["notes"]:
        if "startTick" in n:
            out.append({"pitch": int(n["pitch"]),
                        "sec": n["startTick"] / PPQ * 60 / bpm})
        else:
            out.append({"pitch": int(n["pitch"]),
                        "sec": float(n["start"]) * 60 / bpm})
    return out


site = {t["instrument"]: site_events(t) for t in orig["tracks"]}
ours = {t["instrument"]: local_events(t) for t in local["tracks"]}


def pc(ev):
    c = Counter(e["pitch"] % 12 for e in ev)
    return c


def cos(a, b):
    x = np.array([a.get(i, 0) for i in range(12)], float)
    y = np.array([b.get(i, 0) for i in range(12)], float)
    d = np.linalg.norm(x) * np.linalg.norm(y)
    return float(x @ y / d) if d else 0.0


def match(a, b, tol=0.15):
    from collections import defaultdict
    byp = defaultdict(list)
    for e in b:
        byp[e["pitch"]].append(e["sec"])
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


print("site tracks:", {k: len(v) for k, v in site.items()})
print("our tracks :", {k: len(v) for k, v in ours.items()})
print()
print("cross pitch-class similarity (site rows x ours cols):")
cols = list(ours)
print(f"{'site':10s} " + " ".join(f"{c:>8s}" for c in cols))
best_map = {}
for sname, sev in site.items():
    row = {c: cos(pc(sev), pc(ours[c])) for c in cols}
    bestc = max(row.items(), key=lambda kv: kv[1])
    best_map[sname] = bestc
    print(f"{sname:10s} " + " ".join(f"{row[c]:8.3f}" for c in cols) +
          f"   best={bestc[0]}({bestc[1]:.3f})")

print()
print("if we map our tracks onto the site's names, how well do notes match?")
print(f"{'site track':10s} {'mapped from':12s} {'site n':>7s} {'ours n':>7s} "
      f"{'hits':>6s} {'recall':>7s}")
rows = []
merged = []
for sname, (cname, sim) in best_map.items():
    sev = site[sname]
    lev = ours[cname]
    # For 弦乐 the site may correspond to more than one of our tracks; test the
    # simple one-to-one mapping first and report it honestly.
    h = match(sev, lev)
    rec = h / max(1, len(sev))
    rows.append({"site": sname, "ours": cname, "site_notes": len(sev),
                 "ours_notes": len(lev), "hits": h, "recall": rec,
                 "pc_similarity": sim})
    print(f"{sname:10s} {cname:12s} {len(sev):7d} {len(lev):7d} {h:6d} {rec:7.3f}")

# Try 弦乐 = other + guitar (the two non-rhythm melodic stems).
if "弦乐" in site and "other" in ours and "guitar" in ours:
    comb = ours["other"] + ours["guitar"]
    h = match(site["弦乐"], comb)
    print()
    print(f"弦乐 mapped from other+guitar: {h}/{len(site['弦乐'])} = "
          f"{h/max(1,len(site['弦乐'])):.3f}")
    rows.append({"site": "弦乐", "ours": "other+guitar",
                 "site_notes": len(site["弦乐"]), "ours_notes": len(comb),
                 "hits": h, "recall": h / max(1, len(site["弦乐"])),
                 "pc_similarity": cos(pc(site["弦乐"]), pc(comb))})

out = {"site_track_notes": {k: len(v) for k, v in site.items()},
       "our_track_notes": {k: len(v) for k, v in ours.items()},
       "mapping": rows}
(OUT / "site_scheme_mapping.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("report:", OUT / "site_scheme_mapping.json")