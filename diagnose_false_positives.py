"""Diagnose where the extra notes come from before changing anything."""
from __future__ import annotations
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, ".")

GT = Path(r"tests\_tmp\ref_render\ground_truth.json")
SEP = Path(r"tests\_tmp\ref_render\sep\htdemucs_6s\reference_song")
gt = json.loads(GT.read_text(encoding="utf-8"))
BPM = float(gt["bpm"])

from server.transcribe_modes import _drum_notes, _notes_from_audio  # noqa: E402

truth = []
for name, ev in gt["tracks"].items():
    truth.extend({"pitch": e["pitch"], "sec": e["sec"], "track": name} for e in ev)
print(f"ground truth: {len(truth)}")

per = {}
for src in ("piano", "guitar", "bass", "drums", "vocals", "other"):
    p = SEP / f"{src}.wav"
    if src == "drums":
        ns = _drum_notes(str(p), BPM)
        got = [{"pitch": int(n["pitch"]), "sec": float(n["start"]) * 60 / BPM,
                "vel": int(n["vel"]), "dur": float(n["dur"])} for n in ns]
    else:
        ns, _ = _notes_from_audio(str(p), BPM)
        got = [{"pitch": int(n["pitch"]), "sec": float(n["start"]) * 60 / BPM,
                "vel": int(n["vel"]), "dur": float(n["dur"])} for n in ns]
    per[src] = got
    print(f"  {src:7s}: {len(got):5d}")

# How much duplication across stems?
buckets = defaultdict(list)
for src, notes in per.items():
    for n in notes:
        key = (n["pitch"], round(n["sec"] * 10))  # 100ms buckets
        buckets[key].append((src, n))

multi = {k: v for k, v in buckets.items() if len(v) > 1}
dup_notes = sum(len(v) - 1 for v in multi.values())
print()
print(f"distinct (pitch,100ms) keys: {len(buckets)}")
print(f"keys hit by >1 stem: {len(multi)}")
print(f"redundant notes if keeping one per key: {dup_notes}")

# Where do the extras live? Check each stem's notes against truth at ±120ms.
def has_truth(n, tol=0.12):
    for t in truth:
        if t["pitch"] == n["pitch"] and abs(t["sec"] - n["sec"]) <= tol:
            return True
    return False

print()
print(f"{'stem':8s} {'notes':>6s} {'matched':>8s} {'false':>7s} {'FP%':>6s} {'median_dur':>11s}")
import statistics
for src, notes in per.items():
    ok = sum(1 for n in notes if has_truth(n))
    fp = len(notes) - ok
    dur = statistics.median([n["dur"] for n in notes]) if notes else 0
    print(f"{src:8s} {len(notes):6d} {ok:8d} {fp:7d} {100*fp/max(1,len(notes)):5.1f}% {dur:11.3f}")

# Are false positives mostly short notes?
allnotes = [(s, n) for s, notes in per.items() for n in notes]
fp = [(s, n) for s, n in allnotes if not has_truth(n)]
tp = [(s, n) for s, n in allnotes if has_truth(n)]
print()
print(f"false positives: {len(fp)}  true positives: {len(tp)}")
for cut in (0.05, 0.08, 0.12, 0.16, 0.25):
    kept_fp = sum(1 for _, n in fp if n["dur"] >= cut)
    kept_tp = sum(1 for _, n in tp if n["dur"] >= cut)
    print(f"  duration >= {cut:.2f}s: keeps TP={kept_tp:5d} FP={kept_fp:5d} "
          f"(precision={kept_tp/max(1,kept_tp+kept_fp):.3f})")

for cut in (40, 50, 60, 70, 80):
    kept_fp = sum(1 for _, n in fp if n["vel"] >= cut)
    kept_tp = sum(1 for _, n in tp if n["vel"] >= cut)
    print(f"  velocity >= {cut}: keeps TP={kept_tp:5d} FP={kept_fp:5d} "
          f"(precision={kept_tp/max(1,kept_tp+kept_fp):.3f})")