"""Where do the missing piano notes go?

Piano recall is 0.294 while 'other' has 1412 notes against 324 true. Test whether
piano notes are being captured but attributed to the wrong stem, or missed
entirely, before changing anything.
"""
from __future__ import annotations
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, ".")

GT = Path(r"tests\_tmp\ref_render\ground_truth.json")
SEP = Path(r"tests\_tmp\ref_render\pipeline_in\htdemucs_6s\reference_song")
gt = json.loads(GT.read_text(encoding="utf-8"))
BPM = float(gt["bpm"])

from server import transcribe_modes as tm  # noqa: E402

STEM_MAP = {"钢琴": "piano", "木吉他": "guitar", "电吉他清音": "guitar",
            "贝斯": "bass", "鼓": "drums", "弦乐": "other", "人声": "vocals"}

raw = {}
for src in ("piano", "guitar", "bass", "drums", "vocals", "other"):
    p = SEP / f"{src}.wav"
    if src == "drums":
        ns = tm._drum_notes(str(p), BPM)
        raw[src] = [{"pitch": int(n["pitch"]), "start": float(n["start"])} for n in ns]
    else:
        ns, _ = tm._notes_from_audio(str(p), BPM)
        raw[src] = ns
print("local per stem:", {k: len(v) for k, v in raw.items()})

piano_truth = [{"pitch": e["pitch"], "sec": e["sec"]} for e in gt["tracks"]["钢琴"]]
print(f"piano truth: {len(piano_truth)}")

TOL = 0.12
# For each piano truth note, which stems detected it?
found_by = defaultdict(int)
not_found = 0
found_any = 0
for t in piano_truth:
    hits = []
    for src, notes in raw.items():
        for n in notes:
            if int(n["pitch"]) == t["pitch"] and abs(float(n["start"]) * 60 / BPM - t["sec"]) <= TOL:
                hits.append(src)
                break
    if hits:
        found_any += 1
        for s in hits:
            found_by[s] += 1
    else:
        not_found += 1

print()
print(f"piano notes detected by at least one stem: {found_any} / {len(piano_truth)}"
      f"  ({100*found_any/len(piano_truth):.1f}%)")
print(f"piano notes missed entirely             : {not_found}"
      f"  ({100*not_found/len(piano_truth):.1f}%)")
print()
print("which stem detected them (a note can appear in several):")
for s, c in sorted(found_by.items(), key=lambda kv: -kv[1]):
    print(f"  {s:7s} {c:5d}")

# Same check for 'other' (string section) truth notes.
other_truth = [{"pitch": e["pitch"], "sec": e["sec"]} for e in gt["tracks"]["弦乐"]]
of = defaultdict(int)
onf = 0
for t in other_truth:
    hits = [src for src, notes in raw.items()
            if any(int(n["pitch"]) == t["pitch"] and
                   abs(float(n["start"]) * 60 / BPM - t["sec"]) <= TOL for n in notes)]
    if hits:
        for s in hits:
            of[s] += 1
    else:
        onf += 1
print()
print(f"string-section truth: {len(other_truth)}")
print(f"  detected {len(other_truth)-onf}, missed {onf}")
print("  by stem:", dict(sorted(of.items(), key=lambda kv: -kv[1])))

# Pitch distribution comparison: are piano notes too high for the tracker?
import statistics
print()
print("pitch ranges:")
print(f"  piano truth : {min(t['pitch'] for t in piano_truth)}..{max(t['pitch'] for t in piano_truth)} "
      f"median {statistics.median(t['pitch'] for t in piano_truth):.0f}")
pl = [int(n["pitch"]) for n in raw["piano"]]
print(f"  piano local : {min(pl)}..{max(pl)} median {statistics.median(pl):.0f}")
ol = [int(n["pitch"]) for n in raw["other"]]
print(f"  other local : {min(ol)}..{max(ol)} median {statistics.median(ol):.0f}")