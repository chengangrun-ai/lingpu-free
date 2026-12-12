"""音频转录原型验证：用 librosa 做基频检测（pyin），把单音/和弦音频转成音符序列。
这是"音频转录"功能的算法核心，先验证可行性再集成到网站。
"""
import numpy as np
import librosa
import os
import sys


def synth_melody(sr=22050, bpm=120):
    """合成一段旋律：C4 D4 E4 G4 A4，每个音 0.5 秒，带泛音和包络"""
    notes = [(60, 0.5), (62, 0.5), (64, 0.5), (67, 0.5), (69, 0.5),
             (67, 0.5), (64, 0.5), (60, 1.0)]
    beat = 60.0 / bpm
    out = np.zeros(int(sr * beat * len(notes)) + sr)
    pos = 0
    for midi, dur in notes:
        f0 = 440.0 * (2 ** ((midi - 69) / 12.0))
        n = int(sr * dur * beat)
        t = np.arange(n) / sr
        # 基频 + 2/3 次泛音，模拟真实乐器
        sig = (1.0 * np.sin(2 * np.pi * f0 * t) +
               0.5 * np.sin(2 * np.pi * 2 * f0 * t) +
               0.25 * np.sin(2 * np.pi * 3 * f0 * t))
        # 攻击-衰减包络
        env = np.exp(-3.0 * t) * (1 - np.exp(-80.0 * t))
        sig = sig * env * 0.3
        out[pos:pos + n] += sig
        pos += n
    return out.astype(np.float32), notes, beat


def transcribe(y, sr, fmin_note=48, fmax_note=84):
    """用 pyin 提取基频 -> 音符"""
    y = librosa.util.normalize(y)
    f0, voiced_flag, voiced_prob = librosa.pyin(
        y, fmin=librosa.midi_to_hz(fmin_note), fmax=librosa.midi_to_hz(fmax_note),
        sr=sr, frame_length=2048, hop_length=512, fill_na=None
    )
    times = librosa.times_like(f0, sr=sr, hop_length=512)

    notes = []
    cur = None
    for i, (f, v) in enumerate(zip(f0, voiced_flag)):
        if v and f is not None and not np.isnan(f) and np.isfinite(f):
            midi = int(round(librosa.hz_to_midi(f)))
            if cur is not None and cur["midi"] == midi:
                cur["end"] = times[i]
            else:
                if cur is not None and cur["end"] - cur["start"] > 0.05:
                    notes.append(cur)
                cur = {"midi": midi, "start": float(times[i]), "end": float(times[i])}
        else:
            if cur is not None:
                if cur["end"] - cur["start"] > 0.05:
                    notes.append(cur)
                cur = None
    if cur is not None and cur["end"] - cur["start"] > 0.05:
        notes.append(cur)
    return notes


def main():
    sr = 22050
    y, truth, beat = synth_melody(sr=sr)
    print("synth samples:", len(y), "duration:", round(len(y) / sr, 2), "s")
    print("truth notes:", [m for m, d in truth])

    got = transcribe(y, sr)
    print("detected count:", len(got))
    for n in got:
        name = librosa.midi_to_note(n["midi"])
        print(f'  {name:5s} midi={n["midi"]:3d}  {n["start"]:.3f}-{n["end"]:.3f}s')

    # 准确率：同名音出现即算命中（顺序不敏感）
    truth_set = [m for m, d in truth]
    got_set = [n["midi"] for n in got]
    hit = sum(1 for m in truth_set if m in got_set)
    print(f"RECALL {hit}/{len(truth_set)} = {hit/len(truth_set)*100:.1f}%")

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe_audio.wav")
    import soundfile as sf
    sf.write(out, y, sr)
    print("saved", out)


if __name__ == "__main__":
    main()
