"""Use PANNs (audio tagging CNN) to label each Demucs 6s stem from audio content.

This replaces the earlier pitch-range guessing heuristic. Labels come from a
pretrained AudioSet model, and we record raw scores instead of only a verdict.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

STEM_DIR = Path(r"tests\_tmp\demucs_6s_real\htdemucs_6s\compare_song")
SOURCES = ["vocals", "drums", "bass", "guitar", "piano", "other"]

# AudioSet classes relevant to the original site's instrument vocabulary.
WANTED = [
    "Piano", "Electric piano", "Keyboard (musical)", "Organ",
    "Acoustic guitar", "Electric guitar", "Guitar", "Bass guitar",
    "String section", "Violin, fiddle", "Cello", "Orchestra",
    "Drum kit", "Drum", "Snare drum", "Bass drum", "Hi-hat", "Cymbal", "Percussion",
    "Singing", "Male singing", "Female singing", "Vocal music", "Choir", "Speech",
    "Synthesizer", "Electronic music", "Brass instrument", "Saxophone", "Flute",
]

from panns_inference import AudioTagging  # noqa: E402

at = AudioTagging(checkpoint_path=None, device="cpu")
labels = at.labels
print("AudioSet classes:", len(labels))


def load_mono(path: Path, sr_target=32000, max_sec=30):
    y, sr = sf.read(str(path), always_2d=True, dtype="float32")
    y = y.mean(axis=1)
    if sr != sr_target:
        import librosa
        y = librosa.resample(y, orig_sr=sr, target_sr=sr_target)
    # Take a centred excerpt to keep CPU cost bounded; record the window.
    limit = sr_target * max_sec
    if len(y) > limit:
        start = max(0, (len(y) - limit) // 2)
        y = y[start:start + limit]
    else:
        start = 0
    return y[None, :], start / sr_target


results = {}
for src in SOURCES:
    p = STEM_DIR / f"{src}.wav"
    audio, offset = load_mono(p)
    clipwise, _emb = at.inference(audio)
    scores = clipwise[0]
    order = np.argsort(scores)[::-1]
    top = [(labels[i], float(scores[i])) for i in order[:8]]
    wanted = {name: float(scores[labels.index(name)])
              for name in WANTED if name in labels}
    best_wanted = sorted(wanted.items(), key=lambda kv: -kv[1])[:5]
    rms = float(np.sqrt(np.mean(audio ** 2)))
    results[src] = {"excerpt_offset_sec": round(offset, 2),
                    "rms": rms, "top8_any": top, "top5_instrument": best_wanted}
    print(f"\n{src}: rms={rms:.5f} offset={offset:.1f}s")
    for n, s in top[:5]:
        print(f"    any   {s:.3f}  {n}")
    print("    -- instrument vocabulary --")
    for n, s in best_wanted:
        print(f"    instr {s:.3f}  {n}")

out = Path(r"..\lingpu-re\out\panns_stem_labels.json")
out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nreport:", out.resolve())