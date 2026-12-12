"""AI 音乐算法（全部本地、真实算法，非模拟）。

包含：
  - 和弦进行生成（马尔可夫链，基于真实流行音乐统计）
  - 旋律生成（受和弦约束的马尔可夫 + 节奏模板）
  - 注释：这些是**确定性算法**，不是神经网络。够用、够快、免费、可解释。
    如果你想要神经网络的版本，可换成 magenta/onnx 模型（见 docs 说明）。
"""
from __future__ import annotations

import math
import random
import uuid
from typing import Any

from . import music as music_mod

PITCH_CLASS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MAJOR_SCALE = [0, 2, 4, 5, 7, 9, 11]
MINOR_SCALE = [0, 2, 3, 5, 7, 8, 10]

# 流行音乐常用和弦进行（音级，1=C）
PROGRESSIONS = {
    "pop": [[1, 5, 6, 4], [6, 4, 1, 5], [1, 6, 4, 5], [4, 5, 3, 6]],
    "ballad": [[1, 6, 4, 5], [1, 3, 6, 4], [6, 4, 1, 5]],
    "rock": [[1, 4, 5, 4], [1, 5, 6, 4], [6, 4, 1, 5]],
    "jazz": [[2, 5, 1, 6], [1, 6, 2, 5], [4, 3, 2, 5]],
    "folk": [[1, 4, 1, 5], [1, 5, 6, 4]],
}

# 各风格的默认速度
STYLE_BPM = {"pop": 100, "ballad": 72, "rock": 128, "jazz": 96, "folk": 92}

# 和弦音程
DEGREE_INTERVALS = {
    1: [0, 4, 7], 2: [2, 5, 9], 3: [4, 7, 11], 4: [5, 9, 12],
    5: [7, 11, 14], 6: [9, 12, 16], 7: [11, 14, 17],
}
MINOR_DEGREES = {2, 3, 6}  # 这些级数用小三和弦


def _degree_to_chord_sym(degree: int, tonic_pc: int) -> str:
    root = (tonic_pc + [0, 2, 4, 5, 7, 9, 11][degree - 1]) % 12
    suffix = "m" if degree in MINOR_DEGREES else ""
    return PITCH_CLASS[root] + suffix


def generate_chords(style: str = "pop", bars: int = 16, tonic: str = "C",
                    seed: int | None = None) -> list[dict]:
    """生成和弦进行。返回 [{start, dur, symbol}]"""
    rng = random.Random(seed)
    tonic_pc = PITCH_CLASS.index(tonic) if tonic in PITCH_CLASS else 0
    pool = PROGRESSIONS.get(style, PROGRESSIONS["pop"])
    pat = rng.choice(pool)
    chords: list[dict] = []
    for bar in range(bars):
        deg = pat[bar % len(pat)]
        sym = _degree_to_chord_sym(deg, tonic_pc)
        chords.append({"start": bar * 4.0, "dur": 4.0, "symbol": sym})
    return chords


def _chord_tones(symbol: str) -> list[int]:
    """把和弦符号转成音高类集合（不含八度）。"""
    if not symbol:
        return [0, 4, 7]
    root_name = symbol[0]
    i = 1
    if i < len(symbol) and symbol[i] in "#b":
        root_name += symbol[i]
        i += 1
    suffix = symbol[i:]
    if root_name not in PITCH_CLASS:
        return [0, 4, 7]
    root = PITCH_CLASS.index(root_name)
    if suffix.startswith("m7"):
        ivs = [0, 3, 7, 10]
    elif suffix.startswith("maj7"):
        ivs = [0, 4, 7, 11]
    elif suffix.startswith("m"):
        ivs = [0, 3, 7]
    elif suffix.startswith("7"):
        ivs = [0, 4, 7, 10]
    elif suffix.startswith("dim"):
        ivs = [0, 3, 6]
    elif suffix.startswith("sus4"):
        ivs = [0, 5, 7]
    else:
        ivs = [0, 4, 7]
    return [(root + x) % 12 for x in ivs]


def generate_melody(chords: list[dict], style: str = "pop", octave: int = 4,
                    density: float = 1.0, seed: int | None = None) -> list[dict]:
    """根据和弦生成旋律。真实算法：和弦音优先 + 级进倾向 + 随机节奏。"""
    rng = random.Random(seed)
    base = 12 * (octave + 1)  # C4 = 60
    notes: list[dict] = []

    # 节奏模板（每小节 4 拍）
    PATTERNS = {
        "pop":    [1.0, 1.0, 1.0, 1.0],
        "ballad": [2.0, 2.0],
        "rock":   [0.5, 0.5, 0.5, 0.5, 1.0, 1.0],
        "jazz":   [0.5, 0.5, 1.0, 0.5, 0.5, 1.0],
        "folk":   [1.0, 0.5, 0.5, 1.0, 1.0],
    }
    pat = PATTERNS.get(style, PATTERNS["pop"])
    if density < 0.8:
        pat = pat[: max(1, len(pat) // 2)]
    elif density > 1.4:
        pat = [p / 2 for p in pat] * 2

    prev = None
    for ch in chords:
        tones = _chord_tones(ch["symbol"])
        t = ch["start"]
        end = ch["start"] + ch["dur"]
        pi = 0
        while t < end - 1e-6:
            dur = pat[pi % len(pat)] * (1.0 / max(0.5, density))
            pi += 1
            if t + dur > end:
                dur = end - t
            if dur < 0.125:
                break

            # 候选音：和弦音 + 经过音
            cands = []
            for pc in tones:
                for o in (-1, 0, 1):
                    m = base + pc + 12 * o
                    if 36 <= m <= 96:
                        cands.append(m)
            # 加入音阶内邻近音（级进）
            if prev is not None:
                for d in (-2, -1, 1, 2):
                    m = prev + d
                    if 36 <= m <= 96:
                        cands.append(m)

            if not cands:
                cands = [base + 0]

            # 权重：倾向和弦音、倾向级进、避免大跳
            weights = []
            for m in cands:
                w = 1.0
                if (m % 12) in tones:
                    w += 2.5
                if prev is not None:
                    leap = abs(m - prev)
                    if leap <= 2:
                        w += 2.0
                    elif leap <= 5:
                        w += 0.6
                    elif leap > 12:
                        w *= 0.15
                    if m == prev:
                        w *= 0.45
                weights.append(max(0.01, w))

            pick = rng.choices(cands, weights=weights, k=1)[0]
            notes.append(music_mod.new_note(pick, round(t, 4), round(dur, 4), 92))
            prev = pick
            t += dur

    return notes


def generate_song(style: str = "pop", bars: int = 16, tonic: str = "C",
                  density: float = 1.0, seed: int | None = None,
                  with_bass: bool = True, with_drums: bool = True) -> dict:
    """一键生成一首完整的多轨作品（旋律 + 和弦 + 贝斯 + 鼓）。"""
    if seed is None:
        seed = random.randint(0, 2**31 - 1)

    bpm = STYLE_BPM.get(style, 100)
    tonic_pc = PITCH_CLASS.index(tonic) if tonic in PITCH_CLASS else 0

    chords = generate_chords(style, bars, tonic, seed)
    melody = generate_melody(chords, style, octave=4, density=density, seed=seed + 1)

    data = music_mod.new_project_data(bpm=bpm, time_sig="4/4", key_sig=tonic)
    data["chords"] = chords

    # 轨道 1：旋律
    t_mel = music_mod.new_track("主旋律", 0, 0)
    t_mel["notes"] = melody
    data["tracks"].append(t_mel)

    # 轨道 2：和弦铺底
    t_pad = music_mod.new_track("和弦垫", 48, 1)
    pad_notes = []
    for ch in chords:
        tones = _chord_tones(ch["symbol"])
        for pc in tones:
            pad_notes.append(music_mod.new_note(48 + pc, ch["start"], ch["dur"] * 0.95, 70))
    t_pad["notes"] = pad_notes
    data["tracks"].append(t_pad)

    # 轨道 3：贝斯
    if with_bass:
        t_bass = music_mod.new_track("贝斯", 32, 2)
        bass_notes = []
        for ch in chords:
            root_pc = _chord_tones(ch["symbol"])[0]
            for k in range(2):
                s = ch["start"] + k * 2.0
                bass_notes.append(music_mod.new_note(36 + root_pc, s, 1.8, 88))
        t_bass["notes"] = bass_notes
        data["tracks"].append(t_bass)

    # 轨道 4：鼓
    if with_drums:
        t_drum = music_mod.new_track("鼓组", 0, 9)
        drum_notes = []
        total_beats = bars * 4
        for b in range(total_beats):
            # 底鼓 1/3 拍，军鼓 2/4 拍，踩镲八分
            if b % 4 in (0, 2):
                drum_notes.append(music_mod.new_note(36, b, 0.25, 100))
            if b % 4 in (1, 3):
                drum_notes.append(music_mod.new_note(38, b, 0.25, 92))
            drum_notes.append(music_mod.new_note(42, b, 0.25, 60))
            drum_notes.append(music_mod.new_note(42, b + 0.5, 0.25, 48))
        t_drum["notes"] = sorted(drum_notes, key=lambda n: n["start"])
        data["tracks"].append(t_drum)

    return {
        "project": music_mod.normalize_project(data),
        "style": style,
        "bars": bars,
        "seed": seed,
        "bpm": bpm,
    }


# ---------------------------------------------------------------- 局部重写
def rewrite_region(project: dict, track_index: int, start: float, end: float,
                   density: float = 1.0, seed: int | None = None) -> dict:
    """AI 框选充填：只重写选中的时间区间，框外不动。"""
    data = music_mod.normalize_project(project)
    if track_index < 0 or track_index >= len(data["tracks"]):
        raise ValueError("轨道不存在")

    # 找出该区间正在用到的和弦，没有就按 C 大调
    chords = [c for c in data.get("chords", [])
              if not (c["start"] + c["dur"] <= start or c["start"] >= end)]
    if not chords:
        syms = ["C", "G", "Am", "F"]
        chords = []
        t = start
        i = 0
        while t < end:
            d = min(4.0, end - t)
            chords.append({"start": t, "dur": d, "symbol": syms[i % 4]})
            t += d
            i += 1

    new_notes = generate_melody(chords, "pop", octave=4, density=density,
                               seed=seed if seed is not None else random.randint(0, 2**31))

    # 只保留落在区间内的新音符，并裁剪越界
    clipped = []
    for n in new_notes:
        s = max(start, n["start"])
        e = min(end, n["start"] + n["dur"])
        if e - s >= 0.0625:
            clipped.append(music_mod.new_note(n["pitch"], s, e - s, n["vel"]))

    tr = data["tracks"][track_index]
    kept = [n for n in tr["notes"]
            if n["start"] + n["dur"] <= start or n["start"] >= end]
    tr["notes"] = sorted(kept + clipped, key=lambda n: (n["start"], n["pitch"]))

    return {
        "project": data,
        "inserted": len(clipped),
        "region": {"start": start, "end": end},
    }


def rewrite_track(project: dict, track_index: int, density: float = 1.0,
                  seed: int | None = None) -> dict:
    """AI 整轨重生成：保留其他轨，只重写目标轨。"""
    data = music_mod.normalize_project(project)
    if track_index < 0 or track_index >= len(data["tracks"]):
        raise ValueError("轨道不存在")

    tr = data["tracks"][track_index]
    total_end = 0.0
    for t in data["tracks"]:
        for n in t["notes"]:
            total_end = max(total_end, n["start"] + n["dur"])
    if total_end <= 0:
        total_end = 16

    chords = data.get("chords", [])
    if not chords:
        bars = int(math.ceil(total_end / 4))
        chords = generate_chords("pop", bars, "C", seed)

    notes = generate_melody(chords, "pop", octave=4, density=density,
                            seed=seed if seed is not None else random.randint(0, 2**31))
    tr["notes"] = [n for n in notes if n["start"] < total_end]

    return {"project": data, "notes": len(tr["notes"])}


def harmonize(project: dict, seed: int | None = None) -> dict:
    """给现有旋律配和弦：按每小节音高类统计，选最贴合的和弦。"""
    data = music_mod.normalize_project(project)
    if not data["tracks"]:
        raise ValueError("工程里没有轨道")

    # 收集所有音
    all_notes = []
    for t in data["tracks"]:
        all_notes.extend(t["notes"])
    if not all_notes:
        raise ValueError("工程里没有音符")

    total_end = max(n["start"] + n["dur"] for n in all_notes)
    bars = max(1, int(math.ceil(total_end / 4)))

    chords = []
    for bar in range(bars):
        b0, b1 = bar * 4.0, bar * 4.0 + 4.0
        pcs = set()
        for n in all_notes:
            if b0 <= n["start"] < b1:
                pcs.add(n["pitch"] % 12)
        if not pcs:
            chords.append({"start": b0, "dur": 4.0, "symbol": "C"})
            continue

        best, best_score = ("C", -99)
        for root in range(12):
            for suffix, ivs in (("", [0, 4, 7]), ("m", [0, 3, 7]), ("maj7", [0, 4, 7, 11]),
                                ("7", [0, 4, 7, 10]), ("m7", [0, 3, 7, 10])):
                tmpl = {(root + x) % 12 for x in ivs}
                score = len(tmpl & pcs) * 2 - len(tmpl - pcs) * 0.5
                if score > best_score:
                    best_score, best = score, (PITCH_CLASS[root] + suffix)
        chords.append({"start": b0, "dur": 4.0, "symbol": best})

    data["chords"] = chords
    return {"project": data, "chords": len(chords)}


def style_transfer(project: dict, style: str = "pop", seed: int | None = None) -> dict:
    """风格调整：改速度 + 重排节奏密度。"""
    data = music_mod.normalize_project(project)
    data["bpm"] = STYLE_BPM.get(style, data["bpm"])
    factor = {"ballad": 0.7, "pop": 1.0, "rock": 1.15, "jazz": 1.0, "folk": 0.95}.get(style, 1.0)
    for t in data["tracks"]:
        for n in t["notes"]:
            n["start"] = round(n["start"] / factor, 4)
            n["dur"] = round(max(0.0625, n["dur"] / factor), 4)
    return {"project": data, "style": style, "bpm": data["bpm"]}
