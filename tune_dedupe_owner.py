"""Find the best cross-stem assignment rule by measuring, not guessing.

For every duplicated note we know which stem the ground truth says it belongs to,
so we can measure how well each candidate rule assigns ownership.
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

# Truth annotated with the stem that should own each note.
truth_by_stem = defaultdict(list)
for name, ev in gt["tracks"].items():
    src = STEM_MAP.get(name)
    if not src:
        continue
    for e in ev:
        truth_by_stem[src].append({"pitch": e["pitch"], "sec": e["sec"]})

raw = {}
for src in ("piano", "guitar", "bass", "drums", "vocals", "other"):
    p = SEP / f"{src}.wav"
    if src == "drums":
        ns = tm._drum_notes(str(p), BPM)
        raw[src] = [{"pitch": int(n["pitch"]), "start": float(n["start"]),
                     "dur": float(n["dur"]), "vel": int(n["vel"])} for n in ns]
    else:
        ns, _ = tm._notes_from_audio(str(p), BPM)
        raw[src] = ns
print("raw per stem:", {k: len(v) for k, v in raw.items()})


def own_stem(pitch, sec, tol=0.12):
    """Which stem does the score say this note belongs to?"""
    for src, evs in truth_by_stem.items():
        for e in evs:
            if e["pitch"] == pitch and abs(e["sec"] - sec) <= tol:
                return src
    return None


# Collect duplicates and label them with their true owner.
buckets = defaultdict(list)
for src, notes in raw.items():
    for n in notes:
        key = (int(n["pitch"]), int(round(float(n["start"]) / 0.05)))
        buckets[key].append((src, n))

dups = [(k, v) for k, v in buckets.items() if len(v) > 1]
print(f"duplicate buckets: {len(dups)}")

labeled = []
for (pitch, _b), items in dups:
    sec = float(items[0][1]["start"]) * 60 / BPM
    owner = own_stem(pitch, sec)
    labeled.append((pitch, sec, owner, items))

with_owner = [x for x in labeled if x[2]]
print(f"duplicates with a known true owner: {len(with_owner)}")

# Candidate rules.
def acc(rule):
    ok = 0
    for pitch, sec, owner, items in with_owner:
        pick = rule(pitch, sec, items)
        if pick == owner:
            ok += 1
    return ok / max(1, len(with_owner))


def by_dur_vel(pitch, sec, items):
    return max(items, key=lambda it: (float(it[1].get("dur") or 0),
                                      int(it[1].get("vel") or 0)))[0]


def by_vel_dur(pitch, sec, items):
    return max(items, key=lambda it: (int(it[1].get("vel") or 0),
                                      float(it[1].get("dur") or 0)))[0]


def by_pitch_range(pitch, sec, items):
    """Prior range per stem: bass low, piano wide, guitar mid, other high."""
    prio = {"bass": 0, "drums": 0, "piano": 0, "guitar": 0, "vocals": 0, "other": 0}
    for src, n in items:
        p = int(n["pitch"])
        if src == "bass" and p <= 50:
            prio[src] += 3
        if src == "piano":
            prio[src] += 2 if p >= 48 else 1
        if src == "guitar" and 40 <= p <= 84:
            prio[src] += 2
        if src == "other":
            prio[src] += 1
        if src == "vocals" and 48 <= p <= 76:
            prio[src] += 2
    return max(prio.items(), key=lambda kv: kv[1])[0]


print()
print(f"{'rule':18s} {'assignment accuracy':>20s}")
for name, rule in (("dur+vel", by_dur_vel), ("vel+dur", by_vel_dur),
                   ("pitch range", by_pitch_range)):
    print(f"{name:18s} {acc(rule):20.3f}")

# How often does the note exist in only one stem in the first place?
print()
print(f"notes detected in exactly one stem: {len(buckets)-len(dups)}")
print(f"notes detected in 2+ stems      : {len(dups)}")