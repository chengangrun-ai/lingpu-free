"""Chord estimation + key detection from transcribed notes.

The original site fills chordEvents (79 entries for the test song) and reports the
key as Ab major; our projects had an empty chordEvents and a wrong key (C major),
so the sing-along view said "no chords yet" and every chord would have been spelled
with sharps.

Both are derived here from the notes we already have and then scored against the
site's own labels for the same audio.
"""
from __future__ import annotations
import json
from collections import defaultdict
from pathlib import Path

PPQ = 480

TEMPLATES = {
    "": (0, 4, 7),
    "m": (0, 3, 7),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10),
    "dim": (0, 3, 6),
    "sus4": (0, 5, 7),
    "sus2": (0, 2, 7),
    "m7b5": (0, 3, 6, 10),
}

SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

# Circle-of-fifths position for each major tonic pitch class.
MAJOR_FIFTHS = {0: 0, 7: 1, 2: 2, 9: 3, 4: 4, 11: 5, 6: 6,
                5: -1, 10: -2, 3: -3, 8: -4, 1: -5}

# Krumhansl-Kessler key profiles.
KK_MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KK_MINOR = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


def pitch_class_weights(notes: list[dict]) -> list[float]:
    w = [0.0] * 12
    for n in notes:
        dur = max(0.05, float(n.get("dur", 0.25)))
        # Bass notes anchor the harmony, so weight low pitches slightly higher.
        bonus = 1.0 + max(0, 60 - int(n["pitch"])) / 60.0
        w[int(n["pitch"]) % 12] += dur * bonus
    return w


def estimate_key(notes: list[dict]) -> dict:
    """Krumhansl-Schmuckler style key estimate from the note distribution."""
    w = pitch_class_weights(notes)
    total = sum(w) or 1.0
    w = [x / total for x in w]
    best = None
    for mode, profile in (("major", KK_MAJOR), ("minor", KK_MINOR)):
        p = [x / sum(profile) for x in profile]
        for root in range(12):
            rotated = [p[(i - root) % 12] for i in range(12)]
            score = sum(a * b for a, b in zip(w, rotated))
            if best is None or score > best[0]:
                best = (score, root, mode)
    _s, root, mode = best
    fifths = MAJOR_FIFTHS.get(root, 0)
    if mode == "minor":
        # Relative major sits three semitones up; report minor with its own fifths.
        fifths = MAJOR_FIFTHS.get((root + 3) % 12, 0)
    names = FLAT if fifths < 0 else SHARP
    return {"tonic": names[root], "mode": mode, "fifths": fifths,
            "source": "local-estimate"}


def _names_for(fifths: int) -> list[str]:
    return FLAT if fifths < 0 else SHARP


def estimate_chords(notes: list[dict], bpm: float, beats_per_bar: int = 4,
                    fifths: int = 0, step_beats: int = 1) -> list[dict]:
    """Chord per `step_beats` window, merged when consecutive labels repeat."""
    if not notes:
        return []
    names = _names_for(fifths)
    step = max(PPQ // 4, step_beats * PPQ)
    end_tick = 0
    for n in notes:
        st = int(round(float(n["start"]) * PPQ))
        du = max(1, int(round(float(n["dur"]) * PPQ)))
        end_tick = max(end_tick, st + du)
    if end_tick <= 0:
        return []

    slots = (end_tick + step - 1) // step
    weights = [defaultdict(float) for _ in range(slots)]
    for n in notes:
        st = int(round(float(n["start"]) * PPQ))
        du = max(1, int(round(float(n["dur"]) * PPQ)))
        # Spread a note across every slot it sounds in.
        first = st // step
        last = min(slots - 1, (st + du - 1) // step)
        bonus = 1.0 + max(0, 60 - int(n["pitch"])) / 60.0
        for s in range(first, last + 1):
            weights[s][int(n["pitch"]) % 12] += bonus

    events = []
    for s in range(slots):
        w = weights[s]
        if not w:
            continue
        total = sum(w.values()) or 1.0
        best = None
        for root in range(12):
            for suffix, tmpl in TEMPLATES.items():
                inside = sum(w.get((root + i) % 12, 0.0) for i in tmpl)
                outside = total - inside
                score = inside / total - 0.35 * (outside / total) - 0.012 * len(tmpl)
                if best is None or score > best[0]:
                    best = (score, root, suffix)
        if best is None or best[0] <= 0.15:
            continue
        _sc, root, suffix = best
        events.append({"startTick": s * step, "endTick": (s + 1) * step,
                       "label": names[root] + suffix})

    merged = []
    for e in events:
        if merged and merged[-1]["label"] == e["label"] and merged[-1]["endTick"] == e["startTick"]:
            merged[-1]["endTick"] = e["endTick"]
        else:
            merged.append(dict(e))
    return merged


def strip_ext(label: str) -> str:
    for suf in ("maj7", "m7b5", "sus4", "sus2", "dim", "m7", "7", "m"):
        if label.endswith(suf):
            return label[: -len(suf)] + ("m" if suf.startswith("m") else "")
    return label


if __name__ == "__main__":
    import requests

    OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")
    B = "http://127.0.0.1:8849"
    PID = "6347045881cb45399369c4c5e5f3ae6e"

    proj = requests.get(f"{B}/api/v1/projects/{PID}", timeout=60).json()
    bpm = float(proj.get("bpm") or 76)
    harmonic = {"钢琴", "吉他", "其他", "贝斯"}
    notes = []
    for tr in proj.get("tracks") or []:
        if tr.get("richDataJson") or str(tr.get("instrument")) not in harmonic:
            continue
        for n in json.loads(tr.get("notesJson") or "[]"):
            if "startTick" in n:
                notes.append({"pitch": int(n["pitch"]),
                              "start": n["startTick"] / PPQ,
                              "dur": n.get("durationTicks", 60) / PPQ})
            else:
                notes.append({"pitch": int(n["pitch"]),
                              "start": float(n.get("start", 0)),
                              "dur": float(n.get("dur", 0.25))})

    print(f"harmonic notes: {len(notes)}")
    k = estimate_key(notes)
    print("estimated key:", k)

    site = json.loads((OUT / "original_song_result.json").read_text(encoding="utf-8"))
    site_key = site.get("key") or {}
    print("site key:", site_key)
    site_ev = site.get("chordEvents") or []
    print(f"site chords: {len(site_ev)}  first: {[(e['label'], e['startTick']) for e in site_ev[:6]]}")

    for step in (1, 2):
        ours = estimate_chords(notes, bpm, 4, k["fifths"], step_beats=step)
        our_by = {}
        for e in ours:
            for t in range(e["startTick"], e["endTick"], 120):
                our_by.setdefault(t, e["label"])
        hits = exact = total = 0
        for e in site_ev:
            st = e["startTick"]
            mine = None
            for dt in (0, 120, 240, 480):
                if st + dt in our_by:
                    mine = our_by[st + dt]
                    break
            if mine is None:
                continue
            total += 1
            lab = e["label"]
            if mine == lab:
                exact += 1
                hits += 1
            elif strip_ext(mine) == strip_ext(lab):
                hits += 1
        ratio = hits / total if total else 0
        ex = exact / total if total else 0
        print(f"step={step} beat: chords={len(ours)}  comparable={total}  "
              f"root/quality match={hits} ({ratio:.3f})  exact={exact} ({ex:.3f})")
        if step == 1:
            print("  ours first 8:", [(e["label"], e["startTick"]) for e in ours[:8]])
