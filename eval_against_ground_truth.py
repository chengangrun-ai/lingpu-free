"""Score our pipeline against exact ground truth from the reference score.

Unlike the earlier comparison (which had to align against an unknown reference),
this scores every note against the score that generated the audio, with a single
shared time origin and the shared project tempo.
"""
from __future__ import annotations
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, ".")

GT = Path(r"tests\_tmp\ref_render\ground_truth.json")
SEP = Path(r"tests\_tmp\ref_render\sep\htdemucs_6s\reference_song")
gt = json.loads(GT.read_text(encoding="utf-8"))
BPM = float(gt["bpm"])


def match(a, b, tol):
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


def score(a, b, tol=0.12):
    h = match(a, b, tol)
    pr = h / max(1, len(b))
    re = h / max(1, len(a))
    f1 = 2 * pr * re / max(1e-9, pr + re)
    return h, pr, re, f1


def pitch_class_hist(events):
    h = defaultdict(int)
    for e in events:
        h[e["pitch"] % 12] += 1
    return h


def cos(a, b):
    x = np.array([a.get(i, 0) for i in range(12)], float)
    y = np.array([b.get(i, 0) for i in range(12)], float)
    d = np.linalg.norm(x) * np.linalg.norm(y)
    return float(x @ y / d) if d else 0.0


from server.transcribe_modes import _drum_notes, _notes_from_audio  # noqa: E402

STEM_MAP = {
    "钢琴": "piano", "木吉他": "guitar", "电吉他清音": "guitar",
    "贝斯": "bass", "鼓": "drums", "弦乐": "other", "人声": "vocals",
}

# Local transcription per stem, at the shared project tempo.
local_cache = {}
for src in ("piano", "guitar", "bass", "drums", "vocals", "other"):
    p = SEP / f"{src}.wav"
    if not p.is_file():
        continue
    if src == "drums":
        ns = _drum_notes(str(p), BPM)
        local_cache[src] = [{"pitch": int(n["pitch"]), "sec": float(n["start"]) * 60 / BPM}
                            for n in ns]
    else:
        ns, _ = _notes_from_audio(str(p), BPM)
        local_cache[src] = [{"pitch": int(n["pitch"]), "sec": float(n["start"]) * 60 / BPM}
                            for n in ns]
    print(f"local {src:7s}: {len(local_cache[src])} notes")

print()
print(f"{'原站轨':10s} {'本地源':8s} {'真值':>6s} {'本地':>6s} {'命中':>6s} {'P':>7s} {'R':>7s} {'F1':>7s} {'音级cos':>8s}")
rows = []
for name, events in gt["tracks"].items():
    src = STEM_MAP.get(name)
    if not src or src not in local_cache:
        continue
    a = [{"pitch": e["pitch"], "sec": e["sec"]} for e in events]
    b = local_cache[src]
    h, pr, re, f1 = score(a, b)
    c = cos(pitch_class_hist(a), pitch_class_hist(b))
    rows.append({"track": name, "source": src, "truth": len(a), "local": len(b),
                 "hits": h, "precision": pr, "recall": re, "f1": f1, "pc_cosine": c})
    print(f"{name:10s} {src:8s} {len(a):6d} {len(b):6d} {h:6d} {pr:7.3f} {re:7.3f} {f1:7.3f} {c:8.3f}")

out = Path(r"..\lingpu-re\out\reference_ground_truth_eval.json")
out.write_text(json.dumps({"song": gt["name"], "bpm": BPM,
                           "tolerance_sec": 0.12,
                           "note": "Exact ground truth: audio was rendered from this score.",
                           "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("report:", out.resolve())
