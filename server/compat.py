"""
原版 lingpu 工程数据格式 <-> 本地格式 转换层

原版（从 index-MAIN.js 第 349359/365464 行提取的真实 schema）:

  工程（$2.extend）:
    id, name, description, bpm(int 40-250), timeSignature("4/4"),
    chords: [string], instruments: [string], modelVersion, contentRevision(int>=0),
    trackCount(int>=0), createdAt, updatedAt,
    originType: "uploaded"|"transcribed"|"generated"|"empty",
    measureOverrides, visibility: "private"|"unlisted"|"public",
    allTrackTokensJson: str|null,
    tempoMap: [{tick:int>=0, bpm:number}],      # tick 严格递增
    chordEvents: [{startTick, endTick, label(1-16字符)}],  # 升序不重叠
    key: {tonic, mode:"major"|"minor", fifths},
    tracks: [{index:int>=0, instrument:str(min1), notesJson:str, regionsJson:str, richDataJson:str|null}]

  音符（mo schema，第 344796 行附近）:
    { id, pitch, startTick:int>=0, durationTicks:int>=1, velocity:int(0-127),
      instrument:int>=0, instrumentName:str, trackId:str, pitchBend?, technique? }

本地格式（server/music.py）:
    tracks: [{id, name, instrument(int), channel, muted, solo, volume, pan,
              notes: [{pitch, start(拍), dur(拍), vel}]}]

本模块负责双向转换。PPQ = 480（与原版 nv=480 一致）。
"""
from __future__ import annotations

import json
import uuid

PPQ = 480


# ---------------------------------------------------------------- 本地 -> 原版
# ---------------------------------------------------------------- 调号转换
_KEY_TO_TONIC = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5,
    "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10,
    "B": 11,
}
_KEY_TO_FIFTHS = {
    "C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "C#": 7,
    "F": -1, "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5, "Gb": -6, "Cb": -7,
    "Am": 0, "Em": 1, "Bm": 2, "F#m": 3, "C#m": 4, "G#m": 5, "D#m": 6,
    "Dm": -1, "Gm": -2, "Cm": -3, "Fm": -4, "Bbm": -5,
}


def _key_to_api(key_sig: str) -> dict:
    """Match the observed frontend's canonical tonic spelling and key schema.

    This converts an existing local estimate; it does not establish its accuracy.
    """
    ks = (key_sig or "C").strip()
    minor = ks.endswith("m")
    base = ks[:-1] if minor else ks
    pitch = _KEY_TO_TONIC.get(base, 0)
    fifths_by_major_pc = {0: 0, 7: 1, 2: 2, 9: 3, 4: 4, 11: 5,
                          6: 6, 5: -1, 10: -2, 3: -3, 8: -4, 1: -5}
    fifths = fifths_by_major_pc[(pitch + 3) % 12 if minor else pitch]
    sharp = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
    flat = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
    return {"tonic": (flat if fifths < 0 else sharp)[pitch],
            "mode": "minor" if minor else "major", "fifths": fifths,
            "source": "local-estimate"}


def local_to_original(data: dict, project_meta: dict) -> dict:
    """本地工程数据 -> 原版 API 返回格式"""
    tracks = data.get("tracks") or []

    # 原版 tracks：每轨一个 JSON 字符串
    api_tracks = []
    for i, tr in enumerate(tracks):
        notes = tr.get("notes") or []
        track_id = tr.get("id", f"t{i}")
        # 原版音符格式
        api_notes = []
        max_end_tick = 0
        for n in notes:
            start_tick = int(round(float(n.get("start", 0)) * PPQ))
            dur_tick = max(1, int(round(float(n.get("dur", 1)) * PPQ)))
            max_end_tick = max(max_end_tick, start_tick + dur_tick)
            api_notes.append({
                "id": f"n{uuid.uuid4().hex[:10]}",
                "pitch": int(n.get("pitch", 60)),
                "startTick": start_tick,
                "durationTicks": dur_tick,
                "velocity": int(n.get("vel", 96)),
                "instrument": int(tr.get("instrument", 0)),
                "instrumentName": tr.get("name", "Piano"),
                "trackId": track_id,
            })

        # ★ 关键：原版音符必须挂在 region（片段）里才显示
        # 原版解析代码（editor-layout-Bospghe5.js @621013）：
        #   zy(regionsJson).filter(d => d.endTick > d.startTick)
        #   → region 必须用 startTick + endTick（不是 durationTicks！）
        regions = []
        if api_notes:
            bar_ticks = PPQ * 4
            seg_ticks = bar_ticks * 4      # 4 小节一段
            end_tick = max(max_end_tick, seg_ticks)
            t0 = 0
            while t0 < end_tick:
                seg_end = min(t0 + seg_ticks, end_tick)
                has_notes = any(t0 <= n["startTick"] < seg_end for n in api_notes)
                if has_notes or t0 == 0:
                    regions.append({
                        "id": f"{project_meta['id']}-track-{i}-{t0}",
                        "trackIndex": i,
                        "startTick": t0,
                        "endTick": max(t0 + 1, seg_end),
                    })
                t0 = seg_end

        api_tracks.append({
            "index": i,
            "instrument": tr.get("name") or "Piano",
            "notesJson": json.dumps(api_notes, ensure_ascii=False, separators=(",", ":")),
            "regionsJson": json.dumps(regions, ensure_ascii=False, separators=(",", ":")),
            "richDataJson": tr.get("richDataJson"),
        })

    # 和弦事件：把 chords 转成 chordEvents
    chord_events = []
    for c in (data.get("chords") or []):
        s = int(round(float(c.get("start", 0)) * PPQ))
        d = int(round(float(c.get("dur", 4)) * PPQ))
        sym = str(c.get("symbol", "C"))[:16] or "C"
        e = max(s + 1, s + d)
        chord_events.append({"startTick": s, "endTick": e, "label": sym})
    # 没有现成和弦时，从音符反推（chords2：按起音切分 + 调内先验 + 平滑）。
    # 原站这首歌有 79 个和弦事件，本地一直是空数组，唱谱视图显示「还没有和弦」。
    key_override = None
    if not chord_events:
        try:
            from server import chords as chords_mod
            from server import chords2

            harmonic = {"钢琴", "吉他", "其他", "贝斯", "弦乐"}
            notes = []
            for tr in tracks:
                rd = tr.get("richDataJson")
                if rd:
                    try:
                        meta = json.loads(rd) if isinstance(rd, str) else dict(rd)
                    except (ValueError, TypeError):
                        meta = {}
                    if isinstance(meta, dict) and meta.get("kind") in (
                            "audio-track", "vocal-original"):
                        continue
                if str(tr.get("name") or "") not in harmonic:
                    continue
                for n in tr.get("notes") or []:
                    notes.append({"pitch": int(n["pitch"]),
                                  "start": float(n.get("start", 0)),
                                  "dur": float(n.get("dur", 0.25))})
            if len(notes) >= 40:
                # 存库的 keySignature 可能是转录时的默认 C；用音符重判调号，
                # 否则 Ab 大调的歌会被当成 C 大调，和弦拼法全错。
                stored_key = str(data.get("keySignature") or "C").strip()
                if stored_key in ("", "C"):
                    est = chords_mod.estimate_key(notes)
                    key_name = est["tonic"] + ("m" if est["mode"] == "minor" else "")
                    fifths = est["fifths"]
                    key_override = est
                else:
                    key_name = stored_key
                    fifths = None
                chord_events = chords2.estimate_chords(
                    notes, key_name, fifths, smooth=0.2, min_score=0.3)
        except Exception as exc:  # noqa: BLE001
            print(f"[compat] chord estimate skipped: {exc}", flush=True)
            chord_events = []
    # 必须升序且不重叠
    chord_events.sort(key=lambda x: x["startTick"])
    fixed = []
    for ce in chord_events:
        if fixed and ce["startTick"] < fixed[-1]["endTick"]:
            ce["startTick"] = fixed[-1]["endTick"]
        if ce["endTick"] > ce["startTick"]:
            fixed.append(ce)
    chord_events = fixed

    bpm = int(round(float(data.get("bpm", 120))))
    bpm = max(40, min(250, bpm))

    # allTrackTokensJson：原版用它快速重建轨道（"令牌"= 简化音符序列）
    # 格式对齐 mo schema：id/pitch/startTick/durationTicks/velocity/instrument/instrumentName/trackId
    all_tokens = {}
    for i, tr in enumerate(tracks):
        toks = []
        for n in (tr.get("notes") or []):
            start_tick = int(round(float(n.get("start", 0)) * PPQ))
            dur_tick = max(1, int(round(float(n.get("dur", 1)) * PPQ)))
            toks.append({
                "id": f"n{uuid.uuid4().hex[:10]}",
                "pitch": int(n.get("pitch", 60)),
                "startTick": start_tick,
                "durationTicks": dur_tick,
                "velocity": int(n.get("vel", 96)),
                "instrument": int(tr.get("instrument", 0)),
                "instrumentName": tr.get("name", "Piano"),
                "trackId": tr.get("id", f"t{i}"),
            })
        all_tokens[str(i)] = toks

    return {
        "id": project_meta["id"],
        "name": project_meta.get("name") or "未命名工程",
        "description": project_meta.get("description") or None,
        "bpm": bpm,
        "timeSignature": data.get("timeSignature") or "4/4",
        "chords": [c.get("symbol", "") for c in (data.get("chords") or [])],
        "instruments": [tr.get("name") or "Piano" for tr in tracks],
        "modelVersion": "local-1.0",
        "contentRevision": int(project_meta.get("content_revision") or 1),
        "trackCount": len(tracks),
        "createdAt": project_meta.get("created_at_iso") or "2026-01-01T00:00:00.000Z",
        "updatedAt": project_meta.get("updated_at_iso") or "2026-01-01T00:00:00.000Z",
        "originType": project_meta.get("source") or "uploaded",
        "originFileId": None,
        "measureOverrides": [],
        "visibility": project_meta.get("visibility") or "private",
        "publishedAt": None,
        "takenDown": False,
        "genre": None,
        # ★ 关键：原版靠这个判断轨道是否有内容
        "allTrackTokensJson": json.dumps(all_tokens, ensure_ascii=False, separators=(",", ":")),
        "tempoMap": [{"tick": 0, "bpm": float(bpm)}],
        "chordEvents": chord_events,
        "key": key_override or _key_to_api(data.get("keySignature") or "C"),
        "tracks": api_tracks,
        "readOnly": False,
        "notesPerTrack": [
            json.loads(t["notesJson"]) for t in api_tracks
        ],
    }


# ---------------------------------------------------------------- 原版 -> 本地
def original_to_local(body: dict) -> dict:
    """原版快照请求体 -> 本地工程数据

    原版可能发几种形态：
      A) { tracks: [{index, instrument, notesJson, regionsJson}], bpm, timeSignature, ... }
      B) { state: {...}, contentRevision }
      C) 直接是本地格式
    """
    src = body.get("state") or body.get("snapshot") or body

    # 如果已经是本地格式（有 tracks[].notes 数组），直接用
    trs = src.get("tracks") or []
    if trs and isinstance(trs[0], dict) and isinstance(trs[0].get("notes"), list):
        return _normalize_local(src)

    # 原版格式：tracks[].notesJson 是字符串
    out_tracks = []
    for i, tr in enumerate(trs):
        if not isinstance(tr, dict):
            continue
        nj = tr.get("notesJson")
        notes_raw = []
        if isinstance(nj, str):
            try:
                notes_raw = json.loads(nj)
            except (ValueError, TypeError):
                notes_raw = []
        elif isinstance(nj, list):
            notes_raw = nj

        notes = []
        for n in notes_raw:
            if not isinstance(n, dict):
                continue
            if "startTick" in n:
                start_beat = float(n["startTick"]) / PPQ
                dur_beat = max(0.0625, float(n.get("durationTicks", PPQ)) / PPQ)
            else:
                start_beat = float(n.get("start", 0))
                dur_beat = float(n.get("dur", 1))
            notes.append({
                "pitch": int(n.get("pitch", 60)),
                "start": round(start_beat, 6),
                "dur": round(dur_beat, 6),
                "vel": int(n.get("velocity", n.get("vel", 96))),
            })

        out_tracks.append({
            "id": f"t{i}",
            "name": tr.get("instrument") or f"轨道{i+1}",
            "instrument": 0,
            "channel": i % 16,
            "muted": False,
            "solo": False,
            "volume": 100,
            "pan": 0,
            # Preserve audio-track URLs and other original track metadata across saves.
            "richDataJson": tr.get("richDataJson"),
            "notes": sorted(notes, key=lambda x: (x["start"], x["pitch"])),
        })

    # 和弦
    chords = []
    if src.get("chordEvents"):
        for ce in src["chordEvents"]:
            s = float(ce.get("startTick", 0)) / PPQ
            e = float(ce.get("endTick", PPQ)) / PPQ
            chords.append({
                "start": round(s, 6),
                "dur": round(max(0.25, e - s), 6),
                "symbol": str(ce.get("label", "C"))[:16],
            })
    elif src.get("chords"):
        for i, sym in enumerate(src["chords"]):
            if isinstance(sym, str):
                chords.append({"start": i * 4.0, "dur": 4.0, "symbol": sym[:16]})

    bpm = float(src.get("bpm", 120)) or 120.0
    return {
        "bpm": max(30.0, min(300.0, bpm)),
        "timeSignature": src.get("timeSignature") or "4/4",
        "keySignature": "C",
        "tracks": out_tracks,
        "chords": chords,
    }


def _normalize_local(src: dict) -> dict:
    from server import music as music_mod
    return music_mod.normalize_project({
        "bpm": src.get("bpm", 120),
        "timeSignature": src.get("timeSignature", "4/4"),
        "keySignature": src.get("keySignature", "C"),
        "tracks": src.get("tracks") or [],
        "chords": src.get("chords") or [],
    })
