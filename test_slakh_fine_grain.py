"""Fine-grained separation test on Slakh2100: real instrument stems per track.

Slakh renders each MIDI instrument of a song as its own audio stem and labels the
instrument class. That is the data needed to answer whether the six-source model
places a piano in the piano stem and a guitar in the guitar stem.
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
import soundfile as sf

sys.path.insert(0, ".")

PQ = Path(r"tests\_tmp\slakh\test-00001.parquet")
OUT = Path(r"tests\_tmp\slakh\work")
OUT.mkdir(parents=True, exist_ok=True)

t = pq.read_table(PQ).to_pydict()
print(f"rows: {len(t['audio'])}")

# Group by song directory.
songs = defaultdict(list)
for audio, cls, prog, stem, d in zip(t["audio"], t["inst_class"],
                                     t["midi_program_name"], t["stem_name"],
                                     t["audio_dir"]):
    songs[d].append({"bytes": audio["bytes"], "class": cls,
                     "program": prog, "stem": stem})
print(f"songs: {len(songs)}")

# Prefer songs that contain piano/guitar and a mixdown.
MIXKEYS = {"stem_mix"}
mix_by_dir = {}
for mix, d in zip(t["stem_mix"], t["audio_dir"]):
    mix_by_dir[d] = mix["bytes"]

candidates = []
for d, insts in songs.items():
    classes = {i["class"] for i in insts}
    if "Piano" in classes and ("Guitar" in classes or "Strings" in classes):
        candidates.append(d)
print(f"songs with Piano + (Guitar or Strings): {len(candidates)}")

if not candidates:
    # Fall back to any song with at least two melodic (non-drum) instruments.
    for d, insts in songs.items():
        melodic = [i for i in insts if i["class"] not in ("Drums",)]
        if len(melodic) >= 2:
            candidates.append(d)
    print(f"fallback: songs with >=2 melodic instruments: {len(candidates)}")


def load_bytes(b):
    y, sr = sf.read(io.BytesIO(b), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    return y, sr


def ncc(a, b):
    n = min(len(a), len(b))
    a = a[:n] - a[:n].mean()
    b = b[:n] - b[:n].mean()
    dd = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / dd) if dd else 0.0


CLASS_TO_EXPECT = {"Piano": "piano", "Guitar": "guitar",
                   "Bass": "bass", "Strings": "other",
                   "Organ": "piano", "Chromatic Percussion": "other"}

results = []
for d in candidates[:8]:
    insts = songs[d]
    track_id = Path(d).name
    work = OUT / track_id
    work.mkdir(parents=True, exist_ok=True)

    stems = []
    for i in insts:
        y, sr = load_bytes(i["bytes"])
        stems.append({**i, "y": y, "sr": sr})
    if not stems:
        continue
    sr = stems[0]["sr"]
    n = min(len(s["y"]) for s in stems)
    print(f"\n=== {track_id}: {n/sr:.1f}s, instruments={[s['class'] for s in stems]} ===")

    # Slakh's stem_mix is mostly silent, so build the mixture from the real stems.
    ln = min(len(s["y"]) for s in stems)
    mix = np.zeros(ln, dtype=np.float32)
    for s in stems:
        mix += s["y"][:ln]
    peak = float(np.max(np.abs(mix))) or 1.0
    if peak > 1.0:
        mix = mix / peak

    mix_path = work / "mix.wav"
    sf.write(str(mix_path), mix, sr)
    res = subprocess.run(
        [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
         "-o", str(work / "sep"), str(mix_path)],
        capture_output=True, text=True, timeout=7200)
    if res.returncode != 0:
        print("  demucs failed:", res.stderr[-300:])
        continue
    sep_dir = work / "sep" / "htdemucs_6s" / "mix"
    sep = {}
    for s in ("vocals", "drums", "bass", "other", "piano", "guitar"):
        p = sep_dir / f"{s}.wav"
        if p.is_file():
            y, _ = sf.read(str(p), always_2d=False, dtype="float32")
            y = np.asarray(y, dtype=np.float32)
            if y.ndim > 1:
                y = y.mean(axis=1)
            if len(y) != len(mix):
                y = y[:len(mix)] if len(y) > len(mix) else np.pad(y, (0, len(mix) - len(y)))
            sep[s] = y
    if not sep:
        continue

    ok = total = 0
    print(f"  {'instrument':22s} " + " ".join(f"{s:>7s}" for s in sep) + "  assigned")
    for st in stems:
        cls = st["class"]
        exp = CLASS_TO_EXPECT.get(cls)
        if exp is None:
            continue
        y = st["y"][:len(mix)]
        if float(np.sqrt(np.mean(y ** 2))) < 1e-4:
            continue
        row = {s: ncc(y, sep[s]) for s in sep}
        best = max(row.items(), key=lambda kv: kv[1])
        hit = best[0] == exp
        total += 1
        ok += hit
        print(f"  {cls[:20]:22s} " + " ".join(f"{row[s]:7.3f}" for s in sep) +
              f"  {best[0]} {'OK' if hit else 'MISS'}")
    if total:
        print(f"  -> {ok}/{total}")
        results.append({"track": track_id, "matches": ok, "total": total,
                        "seconds": n / sr})

tot = sum(r["matches"] for r in results)
poss = sum(r["total"] for r in results)
print()
print(f"TOTAL: {tot}/{poss} instruments land on their expected stem")
if results:
    print("per track:", ", ".join(f"{r['track'][:10]} {r['matches']}/{r['total']}" for r in results))

out = Path(r"..\lingpu-re\out\slakh_fine_grain.json")
out.write_text(json.dumps({"source": "Slakh2100 (tvergho/slakh parquet)",
                           "results": results, "total_matches": tot,
                           "total_possible": poss}, ensure_ascii=False, indent=2),
               encoding="utf-8")
print("report:", out.resolve())