"""Upper-bound check: transcribe the unseparated mix instead of stems.

This isolates whether accuracy loss comes from the separator or from the note
transcriber itself, using the same ground truth and the same scoring code.
"""
from __future__ import annotations
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, ".")

GT = Path(r"tests\_tmp\ref_render\ground_truth.json")
MIX = Path(r"tests\_tmp\ref_render\reference_song.wav")
gt = json.loads(GT.read_text(encoding="utf-8"))
BPM = float(gt["bpm"])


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


from basic_pitch.inference import predict  # noqa: E402

_out, midi, _ = predict(str(MIX), onset_threshold=0.5, frame_threshold=0.3,
                        minimum_note_length=80, melodia_trick=False)
poly = [{"pitch": int(n.pitch), "sec": float(n.start)}
        for inst in midi.instruments for n in inst.notes]
print(f"polyphonic pass over the raw mix: {len(poly)} notes")

all_truth = []
for name, events in gt["tracks"].items():
    if name == "鼓":
        continue
    all_truth.extend({"pitch": e["pitch"], "sec": e["sec"]} for e in events)
print(f"pitched ground-truth notes: {len(all_truth)}")

h = match(all_truth, poly)
pr = h / max(1, len(poly))
re = h / max(1, len(all_truth))
f1 = 2 * pr * re / max(1e-9, pr + re)
print()
print("UPPER BOUND (no separation, all pitched tracks together)")
print(f"  hits={h} precision={pr:.3f} recall={re:.3f} F1={f1:.3f}")

# Compare with the separated pipeline total from the previous evaluation.
prev = json.loads(Path(r"..\lingpu-re\out\reference_ground_truth_eval.json").read_text(encoding="utf-8"))
sep_hits = sum(r["hits"] for r in prev["rows"] if r["track"] != "鼓")
sep_local = sum(r["local"] for r in prev["rows"] if r["track"] != "鼓")
sep_truth = sum(r["truth"] for r in prev["rows"] if r["track"] != "鼓")
sp = sep_hits / max(1, sep_local)
sr_ = sep_hits / max(1, sep_truth)
sf1 = 2 * sp * sr_ / max(1e-9, sp + sr_)
print()
print("SEPARATED PIPELINE (same pitched tracks)")
print(f"  hits={sep_hits} precision={sp:.3f} recall={sr_:.3f} F1={sf1:.3f}")

out = Path(r"..\lingpu-re\out\upper_bound_comparison.json")
out.write_text(json.dumps({
    "mix_polyphonic": {"notes": len(poly), "hits": h, "precision": pr, "recall": re, "f1": f1},
    "separated": {"notes": sep_local, "hits": sep_hits, "precision": sp, "recall": sr_, "f1": sf1},
    "ground_truth_pitched": len(all_truth),
}, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("report:", out.resolve())
