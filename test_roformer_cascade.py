"""Roformer cascade: does a top open-source instrumental model recover guitar?

The audio-separator catalog has 169 models but only htdemucs_6s splits guitar from
piano. However BS-Roformer scores far higher on instrumental separation (SDR 16.45
vs Demucs ~9). So: run BS-Roformer to get a clean instrumental, then run
htdemucs_6s on that instrumental so guitar/piano compete on cleaner audio.

Measured against Slakh ground truth on the same tracks as the earlier attempts.
"""
from __future__ import annotations
import io
import json
import logging
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf
import librosa

logging.disable(logging.INFO)
sys.path.insert(0, ".")

PQ = Path(r"tests\_tmp\slakh\test-00001.parquet")
OUT = Path(r"tests\_tmp\slakh\roformer")
OUT.mkdir(parents=True, exist_ok=True)
MAX_TRACKS = 8
SEG = 20.0
SR = 22050

t = pq.read_table(PQ).to_pydict()
songs = defaultdict(list)
for audio, cls, d in zip(t["audio"], t["inst_class"], t["audio_dir"]):
    songs[d].append({"bytes": audio["bytes"], "class": cls})


def load_bytes(b, target=SR):
    y, sr = sf.read(io.BytesIO(b), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    if sr != target:
        y = librosa.resample(y, orig_sr=sr, target_sr=target)
    return y


def load_file(p, target=SR):
    y, sr = sf.read(str(p), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    if sr != target:
        y = librosa.resample(y, orig_sr=sr, target_sr=target)
    return y


def ncc(a, b):
    n = min(len(a), len(b))
    if n < 64:
        return 0.0
    a = a[:n] - a[:n].mean()
    b = b[:n] - b[:n].mean()
    dd = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / dd) if dd else 0.0


EXPECT = {"Piano": "piano", "Guitar": "guitar", "Bass": "bass",
          "Strings": "other", "Strings (continued)": "other"}

# Prepare the Roformer once.
from audio_separator.separator import Separator  # noqa: E402
sep = Separator(output_dir=str(OUT / "stage1"), output_format="WAV",
                model_file_dir=str(OUT / "models"))
sep.load_model("model_bs_roformer_ep_317_sdr_12.9755.ckpt")
print("roformer loaded")

route_a = defaultdict(lambda: [0, 0])
route_c = defaultdict(lambda: [0, 0])
done = 0

for d in sorted(songs):
    if done >= MAX_TRACKS:
        break
    insts = songs[d]
    if not ({"Piano", "Guitar"} & {i["class"] for i in insts}):
        continue
    stems = [{**i, "y": load_bytes(i["bytes"])} for i in insts]
    ln = min(int(SEG * SR), *(len(s["y"]) for s in stems))
    if ln < SR:
        continue
    mix = np.zeros(ln, dtype=np.float32)
    for s in stems:
        mix += s["y"][:ln]
    peak = float(np.max(np.abs(mix))) or 1.0
    if peak > 1.0:
        mix /= peak

    tid = Path(d).name
    work = OUT / tid
    work.mkdir(parents=True, exist_ok=True)
    wav = work / "mix.wav"
    sf.write(str(wav), mix, SR)

    # A: direct 6-source
    a_dir = work / "direct"
    r = subprocess.run([sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
                        "-o", str(a_dir), str(wav)],
                       capture_output=True, text=True, timeout=3600)
    if r.returncode != 0:
        continue
    a_sep = {}
    for s in ("vocals", "drums", "bass", "other", "piano", "guitar"):
        p = a_dir / "htdemucs_6s" / "mix" / f"{s}.wav"
        if p.is_file():
            a_sep[s] = load_file(p)[:ln]

    # C: Roformer instrumental, then 6-source on it
    try:
        outs = sep.separate(str(wav))
    except Exception as e:
        print(f"{tid}: roformer failed {type(e).__name__}: {e}")
        done += 1
        continue
    inst_path = None
    for o in outs or []:
        nm = Path(str(o)).name.lower()
        if "instrumental" in nm:
            inst_path = Path(str(o))
    if inst_path is None and outs:
        inst_path = Path(str(outs[0]))
    c_sep = dict(a_sep)
    if inst_path and inst_path.is_file():
        c_dir = work / "stage2"
        r = subprocess.run([sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
                            "-o", str(c_dir), str(inst_path)],
                           capture_output=True, text=True, timeout=3600)
        if r.returncode == 0:
            stem = inst_path.stem
            for s in ("piano", "guitar", "other"):
                p = c_dir / "htdemucs_6s" / stem / f"{s}.wav"
                if p.is_file():
                    y = load_file(p)
                    c_sep[s] = y[:ln] if len(y) >= ln else np.pad(y, (0, ln - len(y)))

    for st in stems:
        exp = EXPECT.get(st["class"])
        if not exp or exp not in ("piano", "guitar"):
            continue
        y = st["y"][:ln]
        if float(np.sqrt(np.mean(y ** 2))) < 1e-4:
            continue
        for sep_d, bucket in ((a_sep, route_a), (c_sep, route_c)):
            if not sep_d:
                continue
            row = {k: ncc(y, sep_d[k]) for k in ("piano", "guitar", "other") if k in sep_d}
            if not row:
                continue
            best = max(row.items(), key=lambda kv: kv[1])[0]
            bucket[st["class"]][1] += 1
            bucket[st["class"]][0] += (best == exp)
    done += 1
    ga, gc = route_a["Guitar"], route_c["Guitar"]
    print(f"{tid}: A {ga[0]}/{ga[1]}  C(roformer) {gc[0]}/{gc[1]}", flush=True)

print()
print(f"tracks: {done}")
print(f"{'class':8s} {'A direct':>12s} {'C roformer':>12s}")
for cls in ("Guitar", "Piano"):
    a_, c_ = route_a[cls], route_c[cls]
    print(f"{cls:8s} {a_[0]}/{a_[1]:<10d} {c_[0]}/{c_[1]:<10d}")

ga, gc = route_a["Guitar"], route_c["Guitar"]
if ga[1] and gc[1]:
    ra, rc = ga[0] / ga[1], gc[0] / gc[1]
    print()
    print(f"guitar: direct {ra:.3f}  roformer-cascade {rc:.3f}  delta {rc-ra:+.3f}")
    print("ADOPT" if rc > ra + 0.05 else "do not adopt")

out = Path(r"..\lingpu-re\out\roformer_cascade.json")
out.write_text(json.dumps({
    "tracks": done,
    "route_a_direct": {k: {"correct": v[0], "total": v[1]} for k, v in route_a.items()},
    "route_c_roformer": {k: {"correct": v[0], "total": v[1]} for k, v in route_c.items()},
}, ensure_ascii=False, indent=2), encoding="utf-8")
print("report:", out.resolve())