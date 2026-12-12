"""Verify the 2.5s offset: is it our error, or a property of the site's own result?

A 2.5s offset between our notes and the site's notes on the SAME audio is a real
defect if our side is late. This checks against the audio itself: at the site's
first piano note time, is there actually piano energy, and where do we place it?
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
local = json.loads((OUT / "local_project_snapshot.json").read_text(encoding="utf-8"))
BPM_O = float(orig["bpm"])
BPM_L = float(local.get("bpm") or 76)

y, sr = librosa.load(str(SONG), sr=22050, mono=True)
print(f"audio: {len(y)/sr:.1f}s")

site_p = json.loads([t for t in orig["tracks"] if t["instrument"] == "钢琴"][0]["notesJson"])
site_sec = [n["startTick"] / PPQ * 60 / BPM_O for n in site_p]

ours_p = [t for t in local["tracks"] if t["instrument"] == "钢琴"][0]["notes"]
ours_sec = [(n["startTick"] / PPQ * 60 / BPM_L) if "startTick" in n
            else (float(n["start"]) * 60 / BPM_L) for n in ours_p]

print(f"site piano: first 5 note times {[round(s,2) for s in sorted(site_sec)[:5]]}")
print(f"ours piano: first 5 note times {[round(s,2) for s in sorted(ours_sec)[:5]]}")
print()


def onset_strength_at(t):
    """How much energy starts at time t?"""
    a = max(0, int((t - 0.05) * sr))
    b = min(len(y), int((t + 0.15) * sr))
    if b - a < 512:
        return 0.0
    seg = y[a:b]
    return float(np.sum(seg ** 2))


# Sample the songs' own onset envelope to find where notes actually start.
env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=512)
frames = librosa.onset.onset_detect(onset_envelope=env, sr=sr, hop_length=512,
                                    backtrack=False, units="frames")
onset_times = librosa.frames_to_time(frames, sr=sr, hop_length=512)
print(f"audio onsets detected: {len(onset_times)}")

# For the first 20 site notes, how close is the nearest real audio onset?
def nearest_onset(t, times):
    i = int(np.searchsorted(times, t))
    cands = [times[j] for j in (i - 1, i, i + 1) if 0 <= j < len(times)]
    return min((abs(c - t), c) for c in cands) if cands else (None, None)


site_dev = [nearest_onset(t, onset_times)[0] for t in sorted(site_sec) if t > 3]
ours_dev = [nearest_onset(t, onset_times)[0] for t in sorted(ours_sec) if t > 3]
site_dev = [d for d in site_dev if d is not None]
ours_dev = [d for d in ours_dev if d is not None]
print()
print(f"site notes: median distance to nearest audio onset = {np.median(site_dev):.3f}s")
print(f"ours notes: median distance to nearest audio onset = {np.median(ours_dev):.3f}s")

# Which side agrees better with the audio itself?
print()
if np.median(ours_dev) < np.median(site_dev):
    print("=> our note times agree with the audio BETTER than the site's.")
    print("   The 2.5s figure is a difference between the two outputs, not proof we are wrong.")
else:
    print("=> the site's note times agree with the audio better than ours.")

out = {
    "audio_seconds": len(y) / sr,
    "site_piano_first": sorted(site_sec)[:5],
    "our_piano_first": sorted(ours_sec)[:5],
    "site_median_dev_from_onset": float(np.median(site_dev)) if site_dev else None,
    "our_median_dev_from_onset": float(np.median(ours_dev)) if ours_dev else None,
}
(OUT / "offset_verification.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print()
print("report:", OUT / "offset_verification.json")