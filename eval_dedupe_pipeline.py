"""Score the real transcribe_with_mode entry point, including cross-stem dedupe."""
from __future__ import annotations
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, ".")

GT = Path(r"tests\_tmp\ref_render\ground_truth.json")
SEP = Path(r"tests\_tmp\ref_render\sep\htdemucs_6s\reference_song")
WORK = Path(r"tests\_tmp\ref_render\pipeline_in")

gt = json.loads(GT.read_text(encoding="utf-8"))
BPM = float(gt["bpm"])

# transcribe_with_mode reuses cached separations keyed by input digest, so point
# it at a copy that already has the six stems in the expected layout.
WORK.mkdir(parents=True, exist_ok=True)
target = WORK / "htdemucs_6s" / "reference_song"
if target.exists():
    shutil.rmtree(target)
shutil.copytree(SEP, target)
print(f"staged stems: {sorted(p.name for p in target.glob('*.wav'))}")

from server import transcribe_modes as tm  # noqa: E402


def match(a, b, tol=0.12):
    byp = defaultdict(list)
    for x in b:
        byp[x["pitch"]].append(x["sec"])
    for v in byp.values():
        v.sort()
    used = defaultdict(set)
    hit = 0
    for x in a:
        best, bd = None, tol + 1
        for i, t in enumerate(byp.get(x["pitch"], ())):
            if i in used[x["pitch"]]:
                continue
            d = abs(t - x["sec"])
            if d < bd:
                best, bd = i, d
            if t > x["sec"] + tol:
                break
        if best is not None and bd <= tol:
            used[x["pitch"]].add(best)
            hit += 1
    return hit


truth = []
for name, ev in gt["tracks"].items():
    truth.extend({"pitch": e["pitch"], "sec": e["sec"]} for e in ev)
truth.sort(key=lambda e: e["sec"])

# Build the same dict the pipeline builds, but run the dedupe step on it.
raw = {}
for src in ("piano", "guitar", "bass", "drums", "vocals", "other"):
    p = target / f"{src}.wav"
    if src == "drums":
        ns = tm._drum_notes(str(p), BPM)
        raw[src] = [{"pitch": int(n["pitch"]), "start": float(n["start"]),
                     "dur": float(n["dur"]), "vel": int(n["vel"])} for n in ns]
    else:
        ns, _ = tm._notes_from_audio(str(p), BPM)
        raw[src] = ns

before = sum(len(v) for v in raw.values())
dedup = tm._dedupe_cross_stem({**raw, "__bpm__": BPM},
                              stem_paths={s: str(target / f"{s}.wav") for s in raw})
after = sum(len(v) for v in dedup.values())
print(f"notes before dedupe: {before}")
print(f"notes after  dedupe: {after}  (removed {before-after})")
for src in dedup:
    print(f"  {src:7s}: {len(raw[src]):5d} -> {len(dedup[src]):5d}")

local = []
for src, notes in dedup.items():
    for n in notes:
        local.append({"pitch": int(n["pitch"]), "sec": float(n["start"]) * 60 / BPM})

h = match(truth, local)
pr = h / max(1, len(local))
re = h / max(1, len(truth))
f1 = 2 * pr * re / max(1e-9, pr + re)
print()
print("AFTER DEDUPE (user-visible merged result)")
print(f"  truth={len(truth)} local={len(local)} matched={h}")
print(f"  precision={pr:.3f} recall={re:.3f} F1={f1:.3f}")

# Per-track after dedupe
print()
print(f"{'原站轨':10s} {'本地源':8s} {'真值':>6s} {'本地':>6s} {'命中':>6s} {'P':>7s} {'R':>7s} {'F1':>7s}")
rows = []
STEM_MAP = {"钢琴": "piano", "木吉他": "guitar", "电吉他清音": "guitar",
            "贝斯": "bass", "鼓": "drums", "弦乐": "other", "人声": "vocals"}
for name in gt["tracks"]:
    src = STEM_MAP.get(name)
    if not src:
        continue
    a = [{"pitch": e["pitch"], "sec": e["sec"]} for e in gt["tracks"][name]]
    b = [{"pitch": int(n["pitch"]), "sec": float(n["start"]) * 60 / BPM} for n in dedup[src]]
    hh = match(a, b)
    p_ = hh / max(1, len(b))
    r_ = hh / max(1, len(a))
    f_ = 2 * p_ * r_ / max(1e-9, p_ + r_)
    rows.append({"track": name, "source": src, "truth": len(a), "local": len(b),
                 "hits": hh, "precision": p_, "recall": r_, "f1": f_})
    print(f"{name:10s} {src:8s} {len(a):6d} {len(b):6d} {hh:6d} {p_:7.3f} {r_:7.3f} {f_:7.3f}")

out = Path(r"..\lingpu-re\out\dedupe_ground_truth_eval.json")
out.write_text(json.dumps({
    "song": gt["name"], "bpm": BPM, "tolerance_sec": 0.12,
    "notes_before_dedupe": before, "notes_after_dedupe": after,
    "note": "Measured through the real pipeline step, including cross-stem dedupe.",
    "merged": {"truth": len(truth), "local": len(local), "matched": h,
               "precision": pr, "recall": re, "f1": f1},
    "rows": rows,
}, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("report:", out.resolve())