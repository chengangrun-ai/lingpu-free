"""多曲目通用性验证：不同输入必须给出不同的正确输出（证明不是硬编码）"""
import io
import math
import struct
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, ".")
from server import engines

TMP = Path("tests/_tmp/generality")
TMP.mkdir(parents=True, exist_ok=True)

SR = 22050


def write_wav(path: Path, samples):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 32767)) for s in samples))


def tone(freq, secs, amp=0.5):
    n = int(SR * secs)
    return [amp * math.sin(2 * math.pi * freq * i / SR) *
            min(1.0, i / (SR * 0.01), (n - i) / (SR * 0.01)) for i in range(n)]


def note(midi, secs=0.5):
    return tone(440.0 * (2 ** ((midi - 69) / 12)), secs)


def silence(secs):
    return [0.0] * int(SR * secs)


# 三首「不同调式/不同音高」的测试曲
CASES = {
    "C大调音阶": ([60, 62, 64, 65, 67, 69, 71, 72], "C"),
    "A小调琶音": ([57, 60, 64, 57, 60, 64], "A"),
    "低音贝斯线": ([36, 38, 40, 41, 43, 36], "C"),
}

print("=" * 72)
print(" 多曲目通用性验证（不同输入 → 不同正确输出）")
print("=" * 72)

results = []
for name, (notes, expect_key) in CASES.items():
    samples = []
    for m in notes:
        samples += note(m, 0.45)
        samples += silence(0.05)
    wav = TMP / f"{name}.wav"
    write_wav(wav, samples)

    t0 = time.time()
    r = engines.transcribe_audio(str(wav))
    el = time.time() - t0

    pitches = sorted({n["pitch"] for t in r["project"]["tracks"] for n in t["notes"]})
    print(f"\n▶ {name}")
    print(f"    输入 MIDI : {notes}")
    print(f"    识别 MIDI : {pitches}")
    print(f"    音符总数  : {r['notes']}")
    print(f"    BPM       : {r['bpm']}")
    print(f"    调号      : {r.get('key')}  (期望近 {expect_key})")
    print(f"    耗时      : {el:.1f}s")

    hit = len(set(pitches) & set(notes))
    acc = hit / len(set(notes)) * 100 if notes else 0
    print(f"    音高命中率: {acc:.0f}%  ({hit}/{len(set(notes))})")
    results.append({"name": name, "input": notes, "output": pitches, "acc": acc})

print("\n" + "=" * 72)
print(" 结论")
print("=" * 72)
all_differ = len({tuple(r["output"]) for r in results}) == len(results)
avg = sum(r["acc"] for r in results) / len(results)
print(f"  三首输出各不相同: {'是 ✓' if all_differ else '否 ✗'}（证明非硬编码）")
print(f"  平均音高命中率  : {avg:.0f}%")
for r in results:
    print(f"    {r['name']:12s} 命中 {r['acc']:.0f}%")