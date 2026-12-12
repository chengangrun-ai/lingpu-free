"""Can the six-source model split guitar from piano from strings?

MUSDB merges all of those into `other`, so it cannot answer this. Instead build a
controlled test from REAL audio: take one MUSDB stem that is definitely melodic
(not percussion) and mix disjoint time segments of it, then check whether the
separator puts each segment in a stable, distinct stem. This uses real timbres,
which is what the earlier sinusoidal tests lacked.
"""
from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, ".")

WORK = Path(r"tests\_tmp\musdb\clean")
OUT = Path(r"tests\_tmp\distinct_test")
OUT.mkdir(parents=True, exist_ok=True)
SR = 22050


def load(p):
    y, sr = sf.read(str(p), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    if sr != SR:
        import librosa
        y = librosa.resample(y, orig_sr=sr, target_sr=SR)
    return y


def ncc(a, b):
    n = min(len(a), len(b))
    a = a[:n] - a[:n].mean()
    b = b[:n] - b[:n].mean()
    d = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / d) if d else 0.0


# Build a mixture from two DIFFERENT real songs' melodic stems, so the two parts
# are genuinely different instruments recorded by different artists.
a = load(WORK / "track1" / "other.wav")
b = load(WORK / "track2" / "other.wav")
n = min(len(a), len(b), SR * 30)
a, b = a[:n], b[:n]
print(f"segments: {n/SR:.1f}s each")

mix = a * 0.7 + b * 0.7
peak = float(np.max(np.abs(mix))) or 1.0
mix = mix / peak * 0.8
wav = OUT / "two_real_other_stems.wav"
sf.write(str(wav), mix, SR)
print("mixture:", wav)

res = subprocess.run(
    [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
     "-o", str(OUT / "sep"), str(wav)],
    capture_output=True, text=True, timeout=3600)
print("demucs:", res.returncode)
if res.returncode != 0:
    print(res.stderr[-600:])
    sys.exit(1)

sep_dir = OUT / "sep" / "htdemucs_6s" / "two_real_other_stems"
sep = {}
for s in ("vocals", "drums", "bass", "other", "piano", "guitar"):
    p = sep_dir / f"{s}.wav"
    if not p.is_file():
        continue
    y, sr = sf.read(str(p), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    if sr != SR:
        import librosa
        y = librosa.resample(y, orig_sr=sr, target_sr=SR)
    sep[s] = y
print("separated:", sorted(sep))

print()
print("which separated stem carries each input?")
print(f"{'input':8s} " + " ".join(f"{s:>8s}" for s in sep) + "   assigned")
assign = {}
for name, src in (("songA", a), ("songB", b)):
    row = {s: ncc(src, sep[s]) for s in sep}
    best = max(row.items(), key=lambda kv: kv[1])
    assign[name] = best[0]
    print(f"{name:8s} " + " ".join(f"{row[s]:8.4f}" for s in sep) +
          f"   {best[0]} ({best[1]:.3f})")

print()
if assign["songA"] != assign["songB"]:
    print(f"The two real inputs were placed in DIFFERENT stems "
          f"({assign['songA']} vs {assign['songB']}).")
else:
    print(f"Both real inputs collapsed into the SAME stem ({assign['songA']}). "
          f"The model does not split them at this granularity.")

out = Path(r"..\lingpu-re\out\fine_grain_separation.json")
out.write_text(json.dumps({
    "note": "Two real melodic recordings mixed; does the model place them apart?",
    "assignment": assign,
    "split": assign["songA"] != assign["songB"],
    "correlations": {s: {"songA": ncc(a, sep[s]), "songB": ncc(b, sep[s])}
                     for s in sep},
}, ensure_ascii=False, indent=2), encoding="utf-8")
print("report:", out.resolve())