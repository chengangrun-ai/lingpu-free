"""人声谱 + 歌词对齐（补齐原站 3 个接口）。

原站真实接口（从 vocal-score-extras-D4twjIdG.js 反解得到，不是猜的）：
  GET   /api/v1/p/{id}/vocal-score          → {status, lyrics, score, ...}
  POST  /api/v1/projects/{id}/vocal-lyrics  → 触发 AI 识别对齐（可传 referenceLyrics）
  PATCH /api/v1/projects/{id}/vocal-lyrics  → 保存人工修正 {revision, characters}
  POST  /api/v1/projects/{id}/vocal-score/ensure → 排队重建

本地实现思路：
  1. 人声谱 = 从工程的「人声」轨取音符，转成简谱 + 音节切分（纯本地，无模型）
  2. 歌词对齐 = 两条路
     a) 有 faster-whisper / whisper 就用它做语音识别拿到字
     b) 没有就按「每音一字」把参考歌词或占位字铺到人声音符上
     两种情况都产出原站要的结构：lyrics[{startTick,endTick,text,chars,notes}]
  3. 状态机对齐原站：none / pending / saving / available
"""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path

PPQ = 480

# 中文/日文/英文都算一个可唱字符
_CHAR_RE = re.compile(r"[\u3400-\u9fff\u3040-\u30ffA-Za-z]")


def _split_chars(text: str) -> list[str]:
    return _CHAR_RE.findall(text or "")


def _is_audio_track(track: dict) -> bool:
    rd = track.get("richDataJson")
    if not rd:
        return False
    try:
        meta = json.loads(rd) if isinstance(rd, str) else dict(rd)
    except (ValueError, TypeError):
        return False
    return isinstance(meta, dict) and meta.get("kind") in (
        "audio-track", "vocal-original")


def vocal_notes(data: dict) -> list[dict]:
    """取人声轨音符，返回 [{pitch, startTick, durationTicks}]（已排序）。"""
    best: list[dict] = []
    for tr in data.get("tracks") or []:
        name = str(tr.get("name") or "")
        if "人声" not in name or _is_audio_track(tr):
            continue
        notes = []
        for n in tr.get("notes") or []:
            notes.append({
                "pitch": int(n["pitch"]),
                "startTick": int(round(float(n.get("start", 0)) * PPQ)),
                "durationTicks": max(1, int(round(float(n.get("dur", 0.25)) * PPQ))),
                "velocity": int(n.get("vel", 96)),
            })
        if len(notes) > len(best):
            best = notes
    best.sort(key=lambda x: x["startTick"])
    return best


def degree_of(pitch: int, tonic_pc: int) -> int:
    """音高 → 简谱级数 1..7（相对主音）。"""
    steps = [0, 2, 4, 5, 7, 9, 11]
    rel = (pitch - tonic_pc) % 12
    # 找最近的音阶级
    best_i, best_d = 1, 99
    for i, s in enumerate(steps):
        d = min(abs(rel - s), 12 - abs(rel - s))
        if d < best_d:
            best_i, best_d = i + 1, d
    return best_i


def _tonic_pc_of(key_name: str) -> int:
    names = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5,
             "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10,
             "Bb": 10, "B": 11}
    k = str(key_name or "C").strip()
    if k.endswith("m") and len(k) > 1:
        k = k[:-1]
    return names.get(k, 0)


def build_score(notes: list[dict], key_name: str, bpm: float,
                beats_per_bar: int = 4) -> dict:
    """人声音符 → 原站 score 结构。

    前端 transform（vocal-score-extras 的 W 函数）读的是：
        score.notation.bars[].symbols[]  → {sourceId, startSec, tieIn}
        score.lyrics.status === "available"
        score.lyrics.characters[]        → {index, text, startSec, noteSourceIds}
    所以这三个字段必须按原站形状给，少一个歌词都渲染不出来。
    """
    if not notes:
        return {"measures": [], "beatsPerBar": beats_per_bar,
                "notation": {"bars": []}, "lyrics": {"status": "none",
                                                     "characters": []}}
    tonic = _tonic_pc_of(key_name)
    beat_sec = 60.0 / max(1.0, bpm)
    bar_ticks = PPQ * beats_per_bar
    by_bar: dict[int, list[dict]] = {}
    for idx, n in enumerate(notes):
        bar = n["startTick"] // bar_ticks
        by_bar.setdefault(bar, []).append((idx, n))

    measures = []
    bars = []
    for bar in sorted(by_bar):
        start_tick = bar * bar_ticks
        seg = []
        symbols = []
        for idx, n in by_bar[bar]:
            deg = degree_of(n["pitch"], tonic)
            octave = (n["pitch"] - tonic) // 12
            start_sec = round(n["startTick"] / PPQ * beat_sec, 3)
            seg.append({
                "midi": n["pitch"], "degree": deg, "octave": octave,
                "startSec": start_sec,
                "endSec": round((n["startTick"] + n["durationTicks"])
                                / PPQ * beat_sec, 3),
                "beat": round((n["startTick"] - start_tick) / PPQ, 3),
                "durationBeats": round(n["durationTicks"] / PPQ, 3),
            })
            # sourceId 是音符的唯一标识，歌词字符靠它挂到音符上
            symbols.append({
                "id": f"s{idx}",
                "sourceId": f"n{idx}",
                "midi": n["pitch"],
                "beat": round((n["startTick"] - start_tick) / PPQ, 3),
                "durationBeats": round(n["durationTicks"] / PPQ, 3),
                "startSec": start_sec,
                "endSec": round((n["startTick"] + n["durationTicks"])
                                / PPQ * beat_sec, 3),
                "tieIn": False, "tieOut": False,
            })
        measures.append({
            "number": bar + 1,
            "startTick": start_tick,
            "endTick": start_tick + bar_ticks,
            "notes": seg,
        })
        bars.append({
            "number": bar + 1,
            "startSec": round(start_tick / PPQ * beat_sec, 3),
            "endSec": round((start_tick + bar_ticks) / PPQ * beat_sec, 3),
            "symbols": symbols,
        })

    return {
        "measures": measures,
        "beatsPerBar": beats_per_bar,
        "tonicPc": tonic,
        "notation": {"version": 1, "grid": 16,
                     "beatsPerBar": beats_per_bar, "bars": bars},
        "lyrics": {"status": "none", "characters": []},
    }


def group_lyrics(notes: list[dict], chars: list[str]) -> list[dict]:
    """把字符铺到人声音符上，生成原站 lyrics 结构。

    一个音符一个字符；字符不够就补「~」（原站也用它表示延音）。
    句子按停顿切：相邻音符间隔 > 1.5 拍就断句。
    """
    if not notes:
        return []
    beats: list[dict] = []
    for i, n in enumerate(notes):
        ch = chars[i] if i < len(chars) else "~"
        beats.append({
            "noteIdx": i,
            "tick": n["startTick"],
            "endTick": n["startTick"] + n["durationTicks"],
            "text": ch,
        })

    sentences: list[dict] = []
    cur: list[dict] = []
    for i, b in enumerate(beats):
        cur.append(b)
        nxt = beats[i + 1] if i + 1 < len(beats) else None
        gap = (nxt["tick"] - b["endTick"]) if nxt else 10 ** 9
        if nxt is None or gap > PPQ * 1.5:
            sentences.append({
                "id": f"ly-{uuid.uuid4().hex[:8]}",
                "startTick": cur[0]["tick"],
                "endTick": cur[-1]["endTick"],
                "text": "".join(x["text"] for x in cur),
                "chars": [{"text": x["text"], "noteIdx": x["noteIdx"],
                           "tick": x["tick"]} for x in cur],
                "notes": [x["noteIdx"] for x in cur],
                "cells": [{"noteIdx": x["noteIdx"], "tick": x["tick"],
                           "text": x["text"]} for x in cur],
                "status": "aligned",
            })
            cur = []
    return sentences


def transcribe_lyrics(audio_path: str | None, expected_len: int) -> tuple[list[str], str]:
    """尝试用本地 ASR 拿到歌词字。

    返回 (chars, engine)。engine 说明实际用了什么，没模型就返回 no-model。

    两个实测坑（都踩过）：
      1. faster-whisper 自带解码器依赖 av，而本机 av 0.16 不认 metadata_errors 参数
         → 必须先自己用 librosa/soundfile 读成 16k 单声道 numpy 再传进去。
      2. vad_filter=True 会把整首歌的人声当成静音过滤掉（实测 0 段 0 字）
         → 必须关掉 VAD，并把 no_speech_threshold 放宽。
    """
    if not audio_path or not Path(audio_path).is_file():
        return [], "no-audio"

    y = _load_16k(audio_path)
    if y is None:
        return [], "decode-failed"

    # 只取前 5 分钟，够覆盖主歌副歌，也不至于拖太久
    y = y[: 16000 * 300]

    # Separated vocal stems come out far below full scale: the only real vocal
    # stem measured on this machine peaked at 0.074 while the accompaniment
    # peaked near 0.7. Whisper on such a quiet signal detects nothing and
    # hallucinates on the rest, so normalise before ASR.
    import numpy as _np
    peak = float(_np.max(_np.abs(y))) if y.size else 0.0
    if peak > 1e-6:
        y = y / peak * 0.7

    try:
        from faster_whisper import WhisperModel
        # Model size is configurable: tiny hallucinates badly on Chinese ("您好您好您好").
        # small/medium cost more CPU time but produce usable text.
        import os as _os
        _size = _os.environ.get("LINGPU_ASR_MODEL", "small")
        model = WhisperModel(_size, device="cpu", compute_type="int8")
        segs, _info = model.transcribe(
            y, language="zh", vad_filter=False,
            condition_on_previous_text=False,
            no_speech_threshold=1.0,
            log_prob_threshold=-2.0,
            compression_ratio_threshold=5.0,
        )
        text = "".join(s.text for s in segs)
        chars = _split_chars(text)
        if chars:
            return chars, f"faster-whisper-{_size}"
    except Exception as exc:  # noqa: BLE001
        print(f"[lyrics] faster-whisper failed: {exc}", flush=True)

    try:
        import whisper
        model = whisper.load_model("tiny")
        out = model.transcribe(y, language="zh", verbose=False)
        chars = _split_chars(out.get("text") or "")
        if chars:
            return chars, "openai-whisper-tiny"
    except Exception as exc:  # noqa: BLE001
        print(f"[lyrics] openai-whisper failed: {exc}", flush=True)

    return [], "no-model"


def _load_16k(path: str):
    """读到 16kHz 单声道 float32 numpy。"""
    try:
        import librosa
        import numpy as np
        y, _sr = librosa.load(path, sr=16000, mono=True)
        y = np.asarray(y, dtype=np.float32)
        return y if y.size else None
    except Exception as exc:  # noqa: BLE001
        print(f"[lyrics] decode failed: {exc}", flush=True)
        return None


def build_payload(data: dict, project_id: str, reference_lyrics: str | None,
                  audio_path: str | None, status: str = "available") -> dict:
    """组装原站 /vocal-score 要返回的完整结构。"""
    notes = vocal_notes(data)
    key = str(data.get("keySignature") or "C")
    bpm = float(data.get("bpm") or 120)
    ts = str(data.get("timeSignature") or "4/4")
    try:
        beats_per_bar = int(ts.split("/")[0])
    except (ValueError, IndexError):
        beats_per_bar = 4

    chars: list[str] = []
    engine = "reference"
    if reference_lyrics:
        chars = _split_chars(reference_lyrics)
    if not chars:
        chars, engine = transcribe_lyrics(audio_path, len(notes))
    if not chars:
        # 既没有参考歌词也没有可用 ASR：给占位符，状态标 pending，
        # 前端会显示「歌词正在对齐」，不假装成功。
        chars = ["~"] * len(notes)
        engine = "placeholder"
        status = "pending" if notes else "none"

    lyrics_groups = group_lyrics(notes, chars)

    score = build_score(notes, key, bpm, beats_per_bar)
    # 歌词要按原站形状塞进 score.lyrics：status + characters[]
    # 前端分组函数（vocal-lyrics-group）逐个字符读这几个字段：
    #   char          字符本身
    #   startSec / endSec  该字的起止秒（用来算换行）
    #   noteSourceIds 挂到哪些音符（空数组会被判为「未挂载」而不显示）
    beat_sec = 60.0 / max(1.0, bpm)
    char_list = []
    for i, (n, ch) in enumerate(zip(notes, chars)):
        char_list.append({
            "index": i,
            "char": ch,
            "text": ch,
            "startSec": round(n["startTick"] / PPQ * beat_sec, 3),
            "endSec": round((n["startTick"] + n["durationTicks"]) / PPQ * beat_sec, 3),
            "noteSourceIds": [f"n{i}"],
        })
    score["lyrics"] = {
        "status": "available" if char_list and engine != "placeholder" else "none",
        "characters": char_list,
        "engine": engine,
    }

    return {
        "projectId": project_id,
        "status": status if notes else "none",
        "hasVocal": bool(notes),
        "hasLyrics": score["lyrics"]["status"] == "available",
        # 顶层 lyrics 对象：前端用它判断 pending / stage，缺了会一直显示「还没有歌词」
        "lyrics": {
            "status": score["lyrics"]["status"],
            "stage": "saving",
            "engine": engine,
            "characters": char_list,
        },
        "lyricsStatus": score["lyrics"]["status"],
        "noteCount": len(notes),
        "lyricsEngine": engine,
        # 分组歌词（句子）另放在 lyricGroups，避免和上面的对象冲突
        "lyricGroups": lyrics_groups,
        "lyricsText": "".join(chars),
        "lyricsRevision": int(time.time()),
        "score": score,
    }
