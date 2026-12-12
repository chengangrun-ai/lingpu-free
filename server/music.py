"""音乐数据模型与 MIDI 引擎。

工程 JSON 结构（所有编辑功能都基于它）：
{
  "bpm": 120,
  "timeSignature": "4/4",
  "keySignature": "C",
  "tracks": [
    {
      "id": "t1",
      "name": "钢琴",
      "instrument": 0,          # General MIDI program 号
      "channel": 0,
      "muted": false,
      "solo": false,
      "volume": 100,
      "pan": 0,
      "notes": [
        {"pitch": 60, "start": 0.0, "dur": 1.0, "vel": 96}   # start/dur 单位：拍
      ]
    }
  ],
  "chords": [
    {"start": 0.0, "dur": 4.0, "symbol": "C"}
  ]
}
"""
from __future__ import annotations

import io
import math
import uuid
from typing import Any

import mido

GM_INSTRUMENTS = [
    "原声钢琴", "明亮钢琴", "电钢琴", "酒吧钢琴", "电钢琴1", "电钢琴2", "羽管键琴", "击弦古钢琴",
    "钢片琴", "钟琴", "八音盒", "颤音琴", "马林巴", "木琴", "管钟", "扬琴",
    "拉杆风琴", "打击风琴", "摇滚风琴", "教堂风琴", "簧风琴", "手风琴", "口琴", "探戈手风琴",
    "尼龙吉他", "钢弦吉他", "电吉他(爵士)", "电吉他(清音)", "电吉他(闷音)", "过载吉他", "失真吉他", "吉他泛音",
    "原声贝斯", "电贝斯(手指)", "电贝斯(拨片)", "无品贝斯", "拍击贝斯1", "拍击贝斯2", "合成贝斯1", "合成贝斯2",
    "小提琴", "中提琴", "大提琴", "低音提琴", "弦乐颤音", "弦乐拨奏", "竖琴", "定音鼓",
    "弦乐合奏1", "弦乐合奏2", "合成弦乐1", "合成弦乐2", "人声合唱", "人声啊", "合成人声", "管弦乐齐奏",
    "小号", "长号", "大号", "弱音小号", "圆号", "铜管合奏", "合成铜管1", "合成铜管2",
    "高音萨克斯", "中音萨克斯", "次中音萨克斯", "上低音萨克斯", "双簧管", "英国管", "巴松管", "单簧管",
    "短笛", "长笛", "竖笛", "排箫", "口哨", "陶笛", "吹管", "合成吹管",
    "方波", "锯齿波", "汽笛风琴", "气笛", "电钢琴(合成)", "吉他(合成)", "人声(合成)", "铜管(合成)",
    "班卓琴", "三味线", "日本筝", "太鼓", "电子鼓", "鼓组", "反向镲", "吉他扫弦",
    "拨弦", "乐队拨弦", "合成拨弦", "布吉拨弦", "天籁", "弓弦", "金属", "光晕",
    "雨声", "音轨声", "水晶", "大气", "明亮", "哥布林", "回声", "科幻",
]

DEFAULT_TRACK = {
    "name": "钢琴",
    "instrument": 0,
    "channel": 0,
    "muted": False,
    "solo": False,
    "volume": 100,
    "pan": 0,
    "notes": [],
}


def new_project_data(bpm: float = 120, time_sig: str = "4/4", key_sig: str = "C") -> dict:
    return {
        "bpm": float(bpm),
        "timeSignature": time_sig,
        "keySignature": key_sig,
        "tracks": [],
        "chords": [],
    }


def new_track(name: str = "钢琴", instrument: int = 0, channel: int = 0) -> dict:
    t = dict(DEFAULT_TRACK)
    t["id"] = "t" + uuid.uuid4().hex[:10]
    t["name"] = name
    t["instrument"] = int(instrument)
    t["channel"] = int(channel)
    t["notes"] = []
    return t


def new_note(pitch: int, start: float, dur: float, vel: int = 96) -> dict:
    return {
        "pitch": int(max(0, min(127, pitch))),
        "start": float(max(0.0, start)),
        "dur": float(max(0.0625, dur)),
        "vel": int(max(1, min(127, vel))),
    }


def normalize_project(data: dict) -> dict:
    """容错：保证结构完整，字段类型正确。"""
    if not isinstance(data, dict):
        data = new_project_data()
    data.setdefault("bpm", 120)
    data.setdefault("timeSignature", "4/4")
    data.setdefault("keySignature", "C")
    data.setdefault("chords", [])
    tracks = data.get("tracks")
    if not isinstance(tracks, list):
        tracks = []
    for i, t in enumerate(tracks):
        if not isinstance(t, dict):
            tracks[i] = new_track()
            continue
        t.setdefault("id", "t" + uuid.uuid4().hex[:10])
        t.setdefault("name", f"轨道{i+1}")
        t.setdefault("instrument", 0)
        t.setdefault("channel", i % 16)
        t.setdefault("muted", False)
        t.setdefault("solo", False)
        t.setdefault("volume", 100)
        t.setdefault("pan", 0)
        notes = t.get("notes")
        if not isinstance(notes, list):
            notes = []
        clean = []
        for n in notes:
            if not isinstance(n, dict):
                continue
            try:
                clean.append(new_note(
                    int(n.get("pitch", 60)),
                    float(n.get("start", 0)),
                    float(n.get("dur", 1)),
                    int(n.get("vel", 96)),
                ))
            except (TypeError, ValueError):
                continue
        t["notes"] = clean
    data["tracks"] = tracks
    data["bpm"] = float(data["bpm"]) if str(data["bpm"]).replace(".", "", 1).isdigit() else 120.0
    if data["bpm"] <= 0:
        data["bpm"] = 120.0
    return data


# ---------------------------------------------------------------- MIDI 导出
TICKS_PER_BEAT = 480


def _midi_safe_name(name: str, fallback: str = "Track") -> str:
    """MIDI 的 track_name 只允许 Latin-1 字符。
    中文轨道名会触发 UnicodeEncodeError，这里转成安全形式：
    纯 ASCII 保留；非 ASCII 则降级成 fallback（并在 MIDI 里保留可辨识编号）。"""
    if not name:
        return fallback
    try:
        name.encode("latin-1")
        return name
    except UnicodeEncodeError:
        # 尝试用 unidecode 式的简化：直接剔除不可编码字符
        safe = "".join(ch for ch in name if ord(ch) < 256)
        safe = safe.strip()
        return safe if safe else fallback


def project_to_midi(data: dict) -> bytes:
    """把工程 JSON 编成标准 MIDI（format 1），任何 DAW 都能打开。"""
    data = normalize_project(data)
    bpm = data["bpm"]
    ts = data.get("timeSignature", "4/4")
    try:
        num, den = ts.split("/")
        num, den = int(num), int(den)
    except (ValueError, AttributeError):
        num, den = 4, 4

    mid = mido.MidiFile(type=1, ticks_per_beat=TICKS_PER_BEAT)

    # 轨道 0：速度/拍号
    meta = mido.MidiTrack()
    mid.tracks.append(meta)
    meta.append(mido.MetaMessage("track_name", name="Lingpu-Free", time=0))
    meta.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0))
    meta.append(mido.MetaMessage(
        "time_signature", numerator=num, denominator=den, time=0))
    meta.append(mido.MetaMessage("end_of_track", time=0))

    for idx, tr in enumerate(data["tracks"]):
        track = mido.MidiTrack()
        mid.tracks.append(track)
        ch = int(tr.get("channel", idx % 16)) % 16
        if ch == 9:  # MIDI channel 10 is reserved for percussion.
            if int(tr.get("instrument", 0)) != 128 and "鼓" not in str(tr.get("name", "")):
                ch = 0
        prog = int(tr.get("instrument", 0)) % 128
        safe_name = _midi_safe_name(tr.get("name", ""), f"Track {idx+1}")
        track.append(mido.MetaMessage("track_name", name=safe_name, time=0))
        track.append(mido.Message("program_change", channel=ch, program=prog, time=0))

        # 音量 / 声像
        vol = int(tr.get("volume", 100)) * 127 // 100
        track.append(mido.Message("control_change", channel=ch, control=7,
                                  value=max(0, min(127, vol)), time=0))
        pan = int((int(tr.get("pan", 0)) + 50) * 127 // 100)
        track.append(mido.Message("control_change", channel=ch, control=10,
                                  value=max(0, min(127, pan)), time=0))

        # 音符事件
        events: list[tuple[int, int, mido.Message]] = []
        for n in tr["notes"]:
            start_tick = int(round(n["start"] * TICKS_PER_BEAT))
            end_tick = int(round((n["start"] + n["dur"]) * TICKS_PER_BEAT))
            if end_tick <= start_tick:
                end_tick = start_tick + 10
            events.append((start_tick, 1, mido.Message(
                "note_on", channel=ch, note=n["pitch"], velocity=n["vel"])))
            events.append((end_tick, 0, mido.Message(
                "note_off", channel=ch, note=n["pitch"], velocity=0)))
        events.sort(key=lambda e: (e[0], e[1]))
        last = 0
        for tick, _, msg in events:
            msg.time = max(0, tick - last)
            track.append(msg)
            last = tick
        track.append(mido.MetaMessage("end_of_track", time=max(0, last - last)))

    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()


# ---------------------------------------------------------------- MIDI 导入
def midi_to_project(raw: bytes) -> dict:
    """读任意标准 MIDI，转成工程结构。支持 format 0 / 1 / 2。"""
    mid = mido.MidiFile(file=io.BytesIO(raw))
    tpb = mid.ticks_per_beat or 480

    # 先抓速度和拍号
    bpm = 120.0
    time_sig = "4/4"
    for track in mid.tracks:
        for msg in track:
            if msg.type == "set_tempo":
                bpm = round(mido.tempo2bpm(msg.tempo), 3)
            elif msg.type == "time_signature":
                time_sig = f"{msg.numerator}/{msg.denominator}"
        if bpm != 120.0:
            break

    tracks: list[dict] = []
    for ti, track in enumerate(mid.tracks):
        notes: list[dict] = []
        active: dict[tuple[int, int], list[tuple[int, int]]] = {}
        program = 0
        names: list[str] = []
        abs_tick = 0
        has_note = False

        for msg in track:
            abs_tick += msg.time
            if msg.type == "track_name":
                names.append(msg.name)
            elif msg.type == "program_change":
                program = msg.program
            elif msg.type == "note_on" and msg.velocity > 0:
                active.setdefault((msg.channel, msg.note), []).append((abs_tick, msg.velocity))
                has_note = True
            elif msg.type in ("note_off",) or (msg.type == "note_on" and msg.velocity == 0):
                key = (msg.channel, msg.note)
                if active.get(key):
                    start_tick, vel = active[key].pop(0)
                    dur_tick = max(1, abs_tick - start_tick)
                    notes.append(new_note(
                        msg.note,
                        start_tick / tpb,
                        dur_tick / tpb,
                        vel,
                    ))

        if not has_note and not notes:
            continue

        name = names[0] if names else f"轨道{len(tracks)+1}"
        t = new_track(name, program, ti % 16 if ti % 16 != 9 else 0)
        t["notes"] = sorted(notes, key=lambda n: (n["start"], n["pitch"]))
        tracks.append(t)

    data = new_project_data(bpm, time_sig)
    data["tracks"] = tracks
    return normalize_project(data)


# ---------------------------------------------------------------- MusicXML 导入
def musicxml_to_project(xml_text: str) -> dict:
    """用 music21 解析 MusicXML，转工程结构。"""
    from music21 import converter

    score = converter.parse(xml_text)
    parts = score.parts if hasattr(score, "parts") and score.parts else [score]

    # 速度
    bpm = 120.0
    ts = "4/4"
    try:
        mm = score.flatten().getElementsByClass("MetronomeMark")
        if mm:
            bpm = float(mm[0].number)
    except Exception:
        pass
    try:
        tss = score.flatten().getElementsByClass("TimeSignature")
        if tss:
            ts = f"{tss[0].numerator}/{tss[0].denominator}"
    except Exception:
        pass

    tracks: list[dict] = []
    for pi, part in enumerate(parts):
        name = getattr(part, "partName", None) or f"轨道{pi+1}"
        instrument = 0
        try:
            inst = part.flatten().getElementsByClass("Instrument")
            if inst and inst[0].midiProgram is not None:
                instrument = int(inst[0].midiProgram)
        except Exception:
            pass

        notes: list[dict] = []
        for el in part.flatten().notes:
            if el.isChord:
                pitches = [p.midi for p in el.pitches]
            else:
                pitches = [el.pitch.midi]
            off = float(el.offset)
            dur = float(el.duration.quarterLength)
            if dur <= 0:
                dur = 0.25
            for p in pitches:
                notes.append(new_note(p, off, dur, 90))

        if not notes:
            continue
        t = new_track(name, instrument, pi % 16 if pi % 16 != 9 else 0)
        t["notes"] = sorted(notes, key=lambda n: (n["start"], n["pitch"]))
        tracks.append(t)

    data = new_project_data(bpm, ts)
    data["tracks"] = tracks
    return normalize_project(data)


# ---------------------------------------------------------------- 统计/工具
def project_stats(data: dict) -> dict:
    data = normalize_project(data)
    total_notes = sum(len(t["notes"]) for t in data["tracks"])
    end = 0.0
    for t in data["tracks"]:
        for n in t["notes"]:
            end = max(end, n["start"] + n["dur"])
    beats_per_bar = 4
    try:
        beats_per_bar = int(data["timeSignature"].split("/")[0])
    except (ValueError, AttributeError):
        pass
    return {
        "tracks": len(data["tracks"]),
        "notes": total_notes,
        "bars": int(math.ceil(end / beats_per_bar)) if end else 0,
        "durationSec": round(end * 60.0 / data["bpm"], 2) if end else 0.0,
        "bpm": data["bpm"],
    }
