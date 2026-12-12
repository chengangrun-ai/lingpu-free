"""What is inside the guitar stem that should not be?

guitar produced more notes than any other stem (1043). If the separator's guitar
output contains non-guitar material, its pitch/timbre profile should differ from a
real guitar stem. This compares the separated guitar output against the real Slakh
guitar stems it was supposed to match.
"""
from __future__ import annotations
import io
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf
import librosa

sys.path.insert(0, ".")

PQ = Path(r"tests\_tmp\slakh\test-00001.parquet")
OUT = Path(r"tests\_tmp\slakh\guitar_diag")
OUT.mkdir(parents=True, exist_ok=True)
MAX_TRACKS = 10
SEG = 20.0

t = pq.read_table(PQ).to_pydict()
songs = defaultdict(list)
for audio, cls, d in zip(t["audio"], t["inst_class"], t["audio_dir"]):
    songs[d].append({"bytes": audio["bytes"], "class": cls})


def load_bytes(b):
    y, sr = sf.read(io.BytesIO(b), always_2d=False, dtype="float32")
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    return y, sr


def profile(y, sr):
    if len(y) < 1024:
        return None
    seg = y[: min(len(y), sr * 5)]
    cen = float(np.mean(librosa.feature.spectral_centroid(y=seg, sr=sr)))
    flat = float(np.mean(librosa.feature.spectral_flatness(y=seg)))
    rms = float(np.sqrt(np.mean(seg ** 2)))
    # Harmonic-to-noise-ish: how much energy sits in sharp peaks.
    spec = np.abs(np.fft.rfft(seg))
    if spec.size < 10:
        return None
    peak = float(np.mean(np.sort(spec)[-max(1, len(spec) // 100):]) / (np.mean(spec) + 1e-12))
    return {"centroid": cen, "flatness": flat, "rms": rms, "peak_ratio": peak}


rows = []
done = 0
for d in sorted(songs):
    if done >= MAX_TRACKS:
        break
    insts = songs[d]
    if "Guitar" not in {i["class"] for i in insts}:
        continue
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

    tid = Path(d).name
    work = OUT / tid
    work.mkdir(parents=True, exist_ok=True)
    sf.write(str(work / "mix.wav"), mix, sr)
    res = subprocess.run(
        [sys.executable, "-m", "demucs", "-n", "htdemucs_6s",
         "-o", str(work / "sep"), str(work / "mix.wav")],
        capture_output=True, text=True, timeout=3600)
    if res.returncode != 0:
        continue
    gp = work / "sep" / "htdemucs_6s" / "mix" / "guitar.wav"
    if not gp.is_file():
        continue
    gy, gsr = sf.read(str(gp), always_2d=False, dtype="float32")
    gy = np.asarray(gy, dtype=np.float32)
    if gy.ndim > 1:
        gy = gy.mean(axis=1)
    if gsr != sr:
        gy = librosa.resample(gy, orig_sr=gsr, target_sr=sr)

    sep_prof = profile(gy, sr)
    real_guitars = [s["y"] for s in stems if s["class"] == "Guitar"]
    real_prof = profile(np.sum([g[:ln] for g in real_guitars], axis=0), sr) if real_guitars else None
    if sep_prof and real_prof:
        rows.append({"track": tid, "sep": sep_prof, "real": real_prof})
        print(f"{tid}")
        print(f"   guitar分轨 centroid={sep_prof['centroid']:7.0f} flat={sep_prof['flatness']:.4f} "
              f"rms={sep_prof['rms']:.5f} peak={sep_prof['peak_ratio']:6.2f}")
        print(f"   real吉他   centroid={real_prof['centroid']:7.0f} flat={real_prof['flatness']:.4f} "
              f"rms={real_prof['rms']:.5f} peak={real_prof['peak_ratio']:6.2f}")
    done += 1

print()
if rows:
    for k in ("centroid", "flatness", "rms", "peak_ratio"):
        sep_v = [r["sep"][k] for r in rows]
        real_v = [r["real"][k] for r in rows]
        print(f"{k:12s} guitar分轨 mean={np.mean(sep_v):10.2f}   "
              f"real吉他 mean={np.mean(real_v):10.2f}   "
              f"ratio={np.mean(sep_v)/max(1e-9,np.mean(real_v)):6.2f}")

out = Path(r"..\lingpu-re\out\guitar_stem_profile.json")
out.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("report:", out.resolve())