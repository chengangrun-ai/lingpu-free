"""Two-stage separation: does splitting 'other' again recover guitar better?

htdemucs_6s puts guitar/piano/other into three separate outputs, and guitar only
lands correctly 51% of the time. A known alternative is to first run the 4-stem
model (which gives a cleaner "other"), then run the 6-source model on that "other"
alone so guitar and piano compete only with each other.

Both routes are scored against Slakh ground truth, which states which audio stem is
which instrument. Nothing is adopted unless it measurably wins.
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
import librosa

sys.path.insert(0, ".")

PQ = Path(r"tests\_tmp\slakh\test-00001.parquet")
OUT = Path(r"tests\_tmp\slakh\cascade")
OUT.mkdir(parents=True, exist_ok=True)
MAX_TRACKS = 12
SEG = 20.0
SR = 22050

t = pq.read_table(PQ).to_pydict()
songs = defaultdict(list)
for audio, cls, d, stem in zip(t["audio"], t["inst_class"], t["audio_dir"], t["stem_name"]):
    songs[d].append({"bytes": audio["bytes"], "class": cls, "stem": stem})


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
    d = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / d) if d else 0.0


EXPECT = {"Piano": "piano", "Guitar": "guitar", "Bass": "bass",
          "Strings": "other", "Strings (continued)": "other"}

route_a = defaultdict(lambda: [0, 0])   # direct 6s
route_b = defaultdict(lambda: [0, 0])   # 4-stem then 6s on other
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

    # Route A: direct 6-source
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

    # Route B: 4-stem, then 6-source applied to that "other" alone
    b_dir = work / "stage1"
    r = subprocess.run([sys.executable, "-m", "demucs", "-n", "htdemucs",
                        "-o", str(b_dir), str(wav)],
                       capture_output=True, text=True, timeout=3600)
    if r.returncode != 0:
        done += 1
        continue
    other1 = b_dir / "htdemucs" / "mix" / "other.wav"
    if not other1.is_file():
        done += 1
        continue
    c_dir = work / "stage2"
    r = subprocess.run([sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
                        "-o", str(c_dir), str(other1)],
                       capture_output=True, text=True, timeout=3600)
    b_sep = dict(a_sep)  # vocals/drums/bass keep route A, only melodic split differs
    if r.returncode == 0:
        for s in ("piano", "guitar", "other"):
            p = c_dir / "htdemucs_6s" / "other" / f"{s}.wav"
            if p.is_file():
                y = load_file(p)
                b_sep[s] = y[:ln] if len(y) >= ln else np.pad(y, (0, ln - len(y)))

    for st in stems:
        exp = EXPECT.get(st["class"])
        if not exp or exp not in ("piano", "guitar"):
            continue
        y = st["y"][:ln]
        if float(np.sqrt(np.mean(y ** 2))) < 1e-4:
            continue
        for route, sep, bucket in (("A", a_sep, route_a), ("B", b_sep, route_b)):
            if not sep:
                continue
            row = {k: ncc(y, sep[k]) for k in ("piano", "guitar", "other") if k in sep}
            if not row:
                continue
            best = max(row.items(), key=lambda kv: kv[1])[0]
            bucket[st["class"]][1] += 1
            bucket[st["class"]][0] += (best == exp)
    done += 1
    ga = route_a["Guitar"]
    gb = route_b["Guitar"]
    print(f"{tid}: A guitar {ga[0]}/{ga[1]}  B guitar {gb[0]}/{gb[1]}", flush=True)

print()
print(f"tracks: {done}")
print(f"{'class':10s} {'A direct':>12s} {'B cascade':>12s}")
for cls in ("Guitar", "Piano"):
    a_, b_ = route_a[cls], route_b[cls]
    print(f"{cls:10s} {a_[0]}/{a_[1]:<10d} {b_[0]}/{b_[1]:<10d}")

ta, tb_ = route_a["Guitar"], route_b["Guitar"]
print()
if tb_[1] and ta[1]:
    ra = ta[0] / ta[1]
    rb = tb_[0] / tb_[1]
    print(f"guitar accuracy: direct {ra:.3f}  cascade {rb:.3f}  delta {rb-ra:+.3f}")
    print("adopt cascade" if rb > ra + 0.05 else "do NOT adopt cascade")

out = Path(r"..\lingpu-re\out\cascade_test.json")
out.write_text(json.dumps({
    "tracks": done, "segment_sec": SEG,
    "route_a_direct": {k: {"correct": v[0], "total": v[1]} for k, v in route_a.items()},
    "route_b_cascade": {k: {"correct": v[0], "total": v[1]} for k, v in route_b.items()},
}, ensure_ascii=False, indent=2), encoding="utf-8")
print("report:", out.resolve())