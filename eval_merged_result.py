"""What the user actually gets: one merged view of the whole transcribed song.

Per-track precision is dragged down by notes that belong to a sibling instrument
(a piano note found in the guitar stem is scored as a false positive there but is
still a correct note overall). This measures the result the user experiences.
"""
from __future__ import annotations
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, ".")

GT = Path(r"tests\_tmp\ref_render\ground_truth.json")
EVAL = Path(r"..\lingpu-re\out\reference_ground_truth_eval.json")
gt = json.loads(GT.read_text(encoding="utf-8"))
ev = json.loads(EVAL.read_text(encoding="utf-8"))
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


truth = []
for name, events in gt["tracks"].items():
    truth.extend({"pitch": e["pitch"], "sec": e["sec"]} for e in events)
truth.sort(key=lambda e: e["sec"])

# The local notes are regenerated here so the merged set is exact.
sys.path.insert(0, ".")
from server.transcribe_modes import _drum_notes, _notes_from_audio  # noqa: E402

SEP = Path(r"tests\_tmp\ref_render\sep\htdemucs_6s\reference_song")
local = []
per_source = {}
for src in ("piano", "guitar", "bass", "drums", "vocals", "other"):
    p = SEP / f"{src}.wav"
    if not p.is_file():
        continue
    if src == "drums":
        ns = _drum_notes(str(p), BPM)
        got = [{"pitch": int(n["pitch"]), "sec": float(n["start"]) * 60 / BPM} for n in ns]
    else:
        ns, _ = _notes_from_audio(str(p), BPM)
        got = [{"pitch": int(n["pitch"]), "sec": float(n["start"]) * 60 / BPM} for n in ns]
    per_source[src] = len(got)
    local.extend(got)
    print(f"{src:7s}: {len(got)}")

print()
print(f"ground truth : {len(truth)} notes")
print(f"local total  : {len(local)} notes")

h = match(truth, local)
pr = h / max(1, len(local))
re = h / max(1, len(truth))
f1 = 2 * pr * re / max(1e-9, pr + re)

print()
print("MERGED RESULT (what the user sees, all tracks together)")
print(f"  matched={h} precision={pr:.3f} recall={re:.3f} F1={f1:.3f}")

# Drums separately, because their pitch semantics differ.
td = [{"pitch": e["pitch"], "sec": e["sec"]} for e in gt["tracks"]["鼓"]]
ld = [{"pitch": int(n["pitch"]), "sec": float(n["start"]) * 60 / BPM}
      for n in _drum_notes(str(SEP / "drums.wav"), BPM)]
hd = match(td, ld)
pd_ = hd / max(1, len(ld))
rd = hd / max(1, len(td))
fd = 2 * pd_ * rd / max(1e-9, pd_ + rd)
print(f"  drums only: matched={hd} precision={pd_:.3f} recall={rd:.3f} F1={fd:.3f}")

out = Path(r"..\lingpu-re\out\merged_ground_truth_eval.json")
out.write_text(json.dumps({
    "song": gt["name"], "bpm": BPM, "tolerance_sec": 0.12,
    "ground_truth_notes": len(truth), "local_notes": len(local),
    "matched": h, "precision": pr, "recall": re, "f1": f1,
    "drums": {"truth": len(td), "local": len(ld), "matched": hd,
              "precision": pd_, "recall": rd, "f1": fd},
    "per_source": per_source,
}, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("report:", out.resolve())