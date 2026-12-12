"""生成一个明确的测试音频（单音+简单旋律），验证视频识谱识别准确度。"""
import math
import wave
import struct

SAMPLE_RATE = 22050
DUR = 1.0


def tone(freq, secs, sr=SAMPLE_RATE):
    out = []
    n = int(sr * secs)
    for i in range(n):
        # 纯正弦，带淡入淡出避免爆音
        env = min(1.0, i / (sr * 0.01), (n - i) / (sr * 0.01))
        v = math.sin(2 * math.pi * freq * i / sr) * 0.5 * max(env, 0.0)
        out.append(v)
    return out


def write_wav(path, samples, sr=SAMPLE_RATE):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        data = b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 32767)) for s in samples)
        w.writeframes(data)


# A4=440Hz 单音，1.5 秒，应被识别为 la4
audio = tone(440.0, 1.5)
from pathlib import Path
out = Path("tests/_tmp/pitch_test_a4.wav")
write_wav(out, audio)
print("生成测试音:", out, out.stat().st_size, "bytes")
print("内容: 440Hz (A4/la4) 纯正弦 1.5 秒")