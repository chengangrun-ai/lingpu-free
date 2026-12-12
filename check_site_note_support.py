"""Do the site's bass/drum notes correspond to anything in the audio?

The separated drum stem is effectively silent in 168-190s, yet the site reports 48
drum notes there. Check the ORIGINAL audio (not our stems) at those exact times: if
there is no low-frequency or transient energy, the site's notes are not supported
by the recording.
"""
from __future__ import annotations
import json
from pathlib import Path

import numpy as np
import librosa

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")
SONG = Path(r"C:\Cami chan\dsh工作塔台\lingpu-free\tests\_tmp\compare_song.mp3")
PPQ = 480

orig = json.loads((OUT / "original_song_result.json").read_text(encoding="utf-8"))
BPM = float(orig["bpm"])

y, sr = librosa.load(str(SONG), sr=22050, mono=True)
print(f"audio {len(y)/sr:.1f}s")


def band_energy_at(t, f_lo, f_hi, win=0.12):
    a = max(0, int((t - 0.03) * sr))
    b = min(len(y), int((t + win) * sr))
    if b - a < 512:
        return 0.0
    seg = y[a:b] * np.hanning(b - a)
    spec = np.abs(np.fft.rfft(seg))
    freqs = np.fft.rfftfreq(len(seg), 1 / sr)
    band = (freqs >= f_lo) & (freqs <= f_hi)
    return float(np.sum(spec[band] ** 2)) if band.any() else 0.0


def rms_at(t, win=0.12):
    a = max(0, int((t - 0.03) * sr))
    b = min(len(y), int((t + win) * sr))
    return float(np.sqrt(np.mean(y[a:b] ** 2))) if b > a else 0.0


# Global reference level from the quietest and loudest parts.
overall = float(np.sqrt(np.mean(y ** 2)))
print(f"whole-file RMS {overall:.4f}")

for name, (flo, fhi) in (("贝斯", (40, 400)), ("鼓", (40, 200))):
    track = next((t for t in orig["tracks"] if t["instrument"] == name), None)
    if not track:
        continue
    ns = json.loads(track.get("notesJson") or "[]")
    times = [n["startTick"] / PPQ * 60 / BPM for n in ns]
    if not times:
        continue
    lo, hi = min(times), max(times)
    energies = [band_energy_at(t, flo, fhi) for t in times]
    rmss = [rms_at(t) for t in times]
    med_e = float(np.median(energies))
    # Compare against the same band measured at random times in the same window.
    rng = np.random.default_rng(0)
    ctrl_t = rng.uniform(lo, hi, size=len(times) * 5)
    ctrl_e = [band_energy_at(t, flo, fhi) for t in ctrl_t]
    med_c = float(np.median(ctrl_e))
    print()
    print(f"site {name}: {len(times)} notes in {lo:.1f}-{hi:.1f}s")
    print(f"  median band energy at site note times : {med_e:.3e}")
    print(f"  median band energy at random times    : {med_c:.3e}")
    print(f"  ratio                                 : {med_e/max(1e-20,med_c):.2f}x")
    print(f"  median RMS at site note times         : {np.median(rmss):.5f}")
    print(f"  whole-file RMS                        : {overall:.5f}")
    verdict = ("notes sit on real audio events" if med_e > med_c * 1.5
               else "no measurable support in the audio")
    print(f"  -> {verdict}")

out = {"audio_rms": overall}
(OUT / "site_note_support.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("(numbers above are the evidence; no claim beyond them)")