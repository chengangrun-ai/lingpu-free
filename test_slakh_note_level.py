"""Note-level accuracy against Slakh's own MIDI ground truth.

Every previous note-level number came from audio I synthesised myself. Slakh ships
the MIDI that rendered each stem, so this is the first measurement of note
accuracy on real, unmodified material.
"""
from __future__ import annotations
import io
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import requests
import soundfile as sf

sys.path.insert(0, ".")

PQ = Path(r"tests\_tmp\slakh\test-00001.parquet")
MIDI_DIR = Path(r"tests\_tmp\slakh\midi2")
MIDI_DIR.mkdir(parents=True, exist_ok=True)
OUT = Path(r"tests\_tmp\slakh\notelevel")
OUT.mkdir(parents=True, exist_ok=True)
MIDI_BASE = ("https://huggingface.co/datasets/aashishbishow/slakh2100_midi_only_redux/"
             "resolve/main/test")
MAX_TRACKS = 6
SEG = 20.0

t = pq.read_table(PQ).to_pydict()
songs = defaultdict(list)
for audio, cls, d, stem in zip(t["audio"], t["inst_class"], t["audio_dir"], t["stem_name"]):
    songs[d].append({"bytes": audio["bytes"], "class": cls, "stem": stem})


def load_bytes(b):
    y, sr = sf.read(io.BytesIO(b), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    return y, sr


def fetch_midi(track_id, stem):
    p = MIDI_DIR / f"{track_id}_{stem}.mid"
    if p.is_file():
        return p.read_bytes()
    url = f"{MIDI_BASE}/{track_id}/MIDI/{stem}.mid"
    r = requests.get(url, timeout=120, headers={"User-Agent": "Mozilla/5.0"})
    if r.status_code != 200:
        return None
    p.write_bytes(r.content)
    return r.content

def midi_notes(raw):
    """Return notes in seconds, using the file's own tempo."""
    import mido
    mf = mido.MidiFile(file=io.BytesIO(raw))
    # Collect the tempo map first, then convert ticks with it.
    tempo_changes = [(0, 500000)]
    notes_raw = []
    for tr in mf.tracks:
        tick = 0
        active = {}
        for msg in tr:
            tick += msg.time
            if msg.type == "set_tempo":
                tempo_changes.append((tick, msg.tempo))
            elif msg.type == "note_on" and msg.velocity > 0:
                active[msg.note] = tick
            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                st = active.pop(msg.note, None)
                if st is not None:
                    notes_raw.append((int(msg.note), st, tick))
    tempo_changes.sort()

    def ticks_to_sec(tk):
        sec, last_tick, cur = 0.0, 0, 500000
        for change_tick, tempo in tempo_changes:
            if change_tick >= tk:
                break
            seg = min(tk, change_tick) - last_tick
            if seg > 0:
                sec += seg / mf.ticks_per_beat * (cur / 1e6)
            last_tick, cur = change_tick, tempo
        sec += (tk - last_tick) / mf.ticks_per_beat * (cur / 1e6)
        return sec

    out = []
    for pitch, st, en in notes_raw:
        sec = ticks_to_sec(st)
        dur = ticks_to_sec(en) - sec
        if dur > 0.02:
            out.append({"pitch": pitch, "sec": sec, "dur": dur})
    return out, 60e6 / tempo_changes[-1][1]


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
        for i, tt in enumerate(byp.get(x["pitch"], ())):
            if i in used[x["pitch"]]:
                continue
            d = abs(tt - x["sec"])
            if d < bd:
                best, bd = i, d
            if tt > x["sec"] + tol:
                break
        if best is not None and bd <= tol:
            used[x["pitch"]].add(best)
            hit += 1
    return hit


from server import transcribe_modes as tm  # noqa: E402

rows = []
done = 0
for d in sorted(songs):
    if done >= MAX_TRACKS:
        break
    insts = songs[d]
    if not ({"Piano", "Guitar", "Bass"} & {i["class"] for i in insts}):
        continue
    import re
    m = re.search(r"(Track\d+)", d)
    if not m:
        continue
    tid = m.group(1)

    stems = [{**i, "y": load_bytes(i["bytes"])[0]} for i in insts]
    sr = load_bytes(insts[0]["bytes"])[1]
    ln = min(int(SEG * sr), *(len(s["y"]) for s in stems))
    if ln < sr:
        continue
    mix = np.zeros(ln, dtype=np.float32)
    for s in stems:
        mix += s["y"][:ln]
    peak = float(np.max(np.abs(mix))) or 1.0
    if peak > 1.0:
        mix /= peak

    work = OUT / tid
    work.mkdir(parents=True, exist_ok=True)
    sf.write(str(work / "mix.wav"), mix, sr)
    res = subprocess.run(
        [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
         "-o", str(work / "sep"), str(work / "mix.wav")],
        capture_output=True, text=True, timeout=3600)
    if res.returncode != 0:
        continue
    sd = work / "sep" / "htdemucs_6s" / "mix"

    EXPECT = {"Piano": "piano", "Guitar": "guitar", "Bass": "bass",
              "Strings": "other", "Strings (continued)": "other"}
    for st in stems:
        exp = EXPECT.get(st["class"])
        if not exp:
            continue
        raw = fetch_midi(tid, st["stem"])
        if not raw:
            continue
        truth_all, bpm = midi_notes(raw)
        truth = [n for n in truth_all if n["sec"] < SEG]
        if len(truth) < 10:
            continue
        sp = sd / f"{exp}.wav"
        if not sp.is_file():
            continue
        # Transcribe with the stem's real tempo so beat counts convert correctly.
        notes, _ = tm._notes_from_audio(str(sp), bpm)
        beat_sec = 60.0 / bpm
        secs = [{"pitch": int(n["pitch"]),
                 "sec": float(n["start"]) * beat_sec} for n in notes]
        if not secs:
            continue
        h = match(truth, secs)
        pr = h / max(1, len(secs))
        re_ = h / max(1, len(truth))
        f1 = 2 * pr * re_ / max(1e-9, pr + re_)
        rows.append({"track": tid, "class": st["class"], "truth": len(truth),
                     "local": len(secs), "hits": h, "precision": pr,
                     "recall": re_, "f1": f1})
        print(f"{tid} {st['class'][:14]:15s} truth={len(truth):4d} local={len(secs):4d} "
              f"hit={h:4d} F1={f1:.3f}", flush=True)
    done += 1

print()
if rows:
    by = defaultdict(list)
    for r in rows:
        by[r["class"]].append(r["f1"])
    print(f"{'class':20s} {'n':>3s} {'mean F1':>8s}")
    for k, v in sorted(by.items(), key=lambda kv: -len(kv[1])):
        print(f"{k:20s} {len(v):3d} {sum(v)/len(v):8.3f}")
    allf = [r["f1"] for r in rows]
    print(f"{'ALL':20s} {len(allf):3d} {sum(allf)/len(allf):8.3f}")

out = Path(r"..\lingpu-re\out\slakh_note_level.json")
out.write_text(json.dumps({"source": "Slakh2100 with its own MIDI ground truth",
                           "tolerance_sec": 0.12, "rows": rows},
                          ensure_ascii=False, indent=2), encoding="utf-8")
print("report:", out.resolve())