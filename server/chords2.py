"""和弦估计（第二版）：按拍对齐的色度加权 + 调内和弦先验 + 平滑。

第一版实测只有 1/79 命中，病灶有三个，这里逐条改：
  1. 拼法错：Ab 大调却用升号写成 G#/D#，标签永远对不上 → 按调号统一用降号拼法。
  2. 窗口错：固定 1 拍切窗，和弦换得比窗快时会被摊平 → 用音符起音点当切分点。
  3. 缺先验：任意三和弦都平等竞争，属和弦/减和弦乱入 → 调内和弦加权，转调惩罚。
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

PPQ = 480

# 和弦模板（相对根音的半音）
TEMPLATES = {
    "": (0, 4, 7),
    "m": (0, 3, 7),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10),
    "dim": (0, 3, 6),
    "dim7": (0, 3, 6, 9),
    "m7b5": (0, 3, 6, 10),
    "sus4": (0, 5, 7),
    "sus2": (0, 2, 7),
    "6": (0, 4, 7, 9),
    "m6": (0, 3, 7, 9),
}

FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# 大调音阶各级上「常用」的和弦类型（罗马数字 I..vii）
MAJOR_DIATONIC = {
    0: {"": 1.35, "maj7": 1.20, "6": 1.05, "7": 0.95},
    2: {"m": 1.25, "m7": 1.15},
    4: {"m": 1.25, "m7": 1.10},
    5: {"": 1.25, "maj7": 1.10, "6": 1.0},
    7: {"": 1.35, "7": 1.20, "6": 1.05},
    9: {"m": 1.25, "m7": 1.10},
    11: {"dim": 0.95, "m7b5": 0.90},
}
# 借用/副属和弦：允许但降权
CHROMATIC_ALLOW = 0.72

MAJOR_FIFTHS = {0: 0, 7: 1, 2: 2, 9: 3, 4: 4, 11: 5, 6: 6,
                5: -1, 10: -2, 3: -3, 8: -4, 1: -5}
NAME_TO_PC = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4,
              "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9,
              "A#": 10, "Bb": 10, "B": 11}


def _names(fifths: int) -> list[str]:
    return FLAT if fifths < 0 else SHARP


def _tonic_pc(key_name: str) -> int:
    k = (key_name or "C").strip()
    if k.endswith("m") and len(k) > 1:
        k = k[:-1]
    return NAME_TO_PC.get(k, 0)


def _diatonic_bonus(root_pc: int, tonic_pc: int, suffix: str) -> float:
    rel = (root_pc - tonic_pc) % 12
    table = MAJOR_DIATONIC.get(rel)
    if table and suffix in table:
        return table[suffix]
    if table:
        return 0.85  # 调内的音，但和弦类型不常见
    return CHROMATIC_ALLOW


def _segments(notes: list[dict], ppq: int = PPQ) -> list[tuple[int, int]]:
    """用「音符起音点」当切分点：每两个相邻起音之间算一段。

    第一版固定 1 拍切窗，遇到半拍换一个和弦的情况必然摊平；用起音点切分
    能跟住实际的换和弦节奏，又不至于每个音都切一刀（同一起音合并）。
    """
    onsets = sorted({int(round(float(n["start"]) * ppq)) for n in notes})
    if not onsets:
        return []
    onsets = [o for o in onsets if o >= 0]
    # 合并过近的起音（<1/8 拍），避免碎成一段一拍都不到的碎片
    merged = [onsets[0]]
    for o in onsets[1:]:
        if o - merged[-1] >= ppq // 2:
            merged.append(o)
    end = max(int(round((float(n["start"]) + float(n["dur"])) * ppq))
              for n in notes)
    segs = []
    for i, start in enumerate(merged):
        stop = merged[i + 1] if i + 1 < len(merged) else max(end, start + ppq)
        if stop > start:
            segs.append((start, stop))
    return segs


def estimate_chords(notes: list[dict], key_name: str = "C", fifths: int | None = None,
                    min_score: float = 0.42, smooth: float = 0.35) -> list[dict]:
    """返回 [{startTick, endTick, label}]，时间单位 tick（PPQ=480）。"""
    if not notes:
        return []
    if fifths is None:
        tonic = _tonic_pc(key_name)
        fifths = MAJOR_FIFTHS.get(tonic, 0)
    names = _names(fifths)
    tonic_pc = _tonic_pc(key_name)

    segs = _segments(notes)
    if not segs:
        return []

    # 每段累计 12 个音级的时长权重（低音加成）
    weights: list[list[float]] = []
    for start, stop in segs:
        w = [0.0] * 12
        for n in notes:
            ns = int(round(float(n["start"]) * PPQ))
            ne = ns + max(1, int(round(float(n["dur"]) * PPQ)))
            overlap = max(0, min(stop, ne) - max(start, ns))
            if overlap <= 0:
                continue
            bonus = 1.0 + max(0, 60 - int(n["pitch"])) / 60.0
            w[int(n["pitch"]) % 12] += overlap * bonus
        weights.append(w)

    # 逐段打分
    scored: list[list[tuple[float, int, str]]] = []
    for w in weights:
        total = sum(w) or 1.0
        cands: list[tuple[float, int, str]] = []
        for root in range(12):
            for suffix, tmpl in TEMPLATES.items():
                inside = sum(w[(root + i) % 12] for i in tmpl) / total
                outside = 1.0 - inside
                # 根音是否真的在响：根音缺失时重罚（转位还能容忍）
                root_energy = w[root] / total
                score = (inside - 0.45 * outside - 0.015 * len(tmpl)
                         + 0.12 * min(root_energy, 0.5))
                score *= _diatonic_bonus(root, tonic_pc, suffix)
                cands.append((score, root, suffix))
        cands.sort(reverse=True)
        scored.append(cands[:8])

    # 平滑：相邻段偏好同一个和弦，避免逐段抖动
    picked: list[tuple[int, str] | None] = [None] * len(segs)
    prev: tuple[int, str] | None = None
    for i, cands in enumerate(scored):
        best = None
        for score, root, suffix in cands:
            bonus = 0.0
            if prev is not None and (root, suffix) == prev:
                bonus = smooth
            elif prev is not None and root == prev[0]:
                bonus = smooth * 0.5
            adj = score + bonus
            if best is None or adj > best[0]:
                best = (adj, root, suffix)
        if best is None or best[0] < min_score:
            picked[i] = prev
            continue
        picked[i] = (best[1], best[2])
        prev = picked[i]

    events: list[dict] = []
    for (start, stop), pick in zip(segs, picked):
        if pick is None:
            continue
        root, suffix = pick
        label = names[root] + suffix
        if events and events[-1]["label"] == label and events[-1]["endTick"] >= start:
            events[-1]["endTick"] = max(events[-1]["endTick"], stop)
        else:
            events.append({"startTick": start, "endTick": stop, "label": label})
    return events


# ---------------------------------------------------------------- 打分
def _norm_root(label: str) -> str:
    """把 G#/Ab 这类同音异名统一，便于只比「和弦本身对不对」。"""
    i = 1
    while i < len(label) and label[i] in "#b":
        i += 1
    root, suf = label[:i], label[i:]
    pc = NAME_TO_PC.get(root)
    if pc is None:
        return label
    return FLAT[pc] + suf


def score_against_site(ours: list[dict], site: list[dict]) -> dict:
    """按时间片比对：每个原站和弦事件，看我们同一时刻给的是什么。

    第一版用「按 120 tick 步进建字典」再查表，但步进是从各自事件起点开始的，
    查表用的绝对 tick 几乎都落不到网格上——79 个事件只有 1 个查到过。
    这里改成按区间查找，任何 tick 都能命中覆盖它的那一段。
    """
    # 区间索引：起点排序 + 二分
    import bisect

    starts = [e["startTick"] for e in ours]
    ends = [e["endTick"] for e in ours]

    def lookup(tick: int) -> str | None:
        i = bisect.bisect_right(starts, tick) - 1
        while i >= 0:
            if starts[i] <= tick < ends[i]:
                return ours[i]["label"]
            if tick >= ends[i]:
                return None
            i -= 1
        return None

    hits = exact = total = 0
    misses = []
    for e in site:
        st = int(e["startTick"])
        mine = None
        for dt in (0, 120, 240, 480, -120):
            mine = lookup(st + dt)
            if mine:
                break
        if mine is None:
            continue
        total += 1
        target = e["label"]
        if mine == target:
            exact += 1
            hits += 1
        elif _norm_root(mine) == _norm_root(target):
            hits += 1
        elif len(misses) < 12:
            misses.append({"tick": st, "site": target, "ours": mine})
    return {"comparable": total, "match": hits,
            "match_ratio": round(hits / total, 4) if total else 0.0,
            "exact": exact,
            "exact_ratio": round(exact / total, 4) if total else 0.0,
            "sample_misses": misses}


def _site_notes_from_project(proj: dict) -> list[dict]:
    """把原站工程（notesJson + startTick）转成本模块用的音符结构。

    注意：原站钢琴轨的 richDataJson 装的是踏板信息（sustain），不是音频轨，
    第一版按「有 richDataJson 就跳过」过滤，把 682 个钢琴音全丢了，
    结果只剩贝斯 39 个音去估和弦——这是 1/79 命中的真正原因。
    """
    out = []
    harmonic = {"钢琴", "吉他", "其他", "贝斯", "弦乐",
                "piano", "guitar", "other", "bass", "strings"}
    for tr in proj.get("tracks") or []:
        if _is_audio_track(tr):
            continue
        if str(tr.get("instrument")) not in harmonic:
            continue
        raw = tr.get("notesJson")
        if not raw:
            continue
        for n in json.loads(raw):
            out.append({"pitch": int(n["pitch"]),
                        "start": n["startTick"] / PPQ,
                        "dur": max(1, n.get("durationTicks", 60)) / PPQ})
    return out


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


if __name__ == "__main__":
    OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")
    site = json.loads((OUT / "original_song_result.json").read_text(encoding="utf-8"))
    notes = _site_notes_from_project(site)
    key_obj = site.get("key") or {}
    key_name = str(key_obj.get("tonic") or "C")
    fifths = key_obj.get("fifths")
    print(f"notes: {len(notes)}  key: {key_name} fifths={fifths}")

    site_events = site.get("chordEvents") or []
    print(f"site chord events: {len(site_events)}")

    for smooth in (0.0, 0.2, 0.35, 0.5):
        ours = estimate_chords(notes, key_name, fifths, smooth=smooth)
        sc = score_against_site(ours, site_events)
        print(f"smooth={smooth}: events={len(ours)} comparable={sc['comparable']} "
              f"match={sc['match']} ({sc['match_ratio']:.3f}) "
              f"exact={sc['exact']} ({sc['exact_ratio']:.3f})")
        if smooth == 0.35:
            (OUT / "chord_estimate_v2.json").write_text(json.dumps(
                {"key": key_name, "fifths": fifths, "events": ours,
                 "site_events": site_events, "score": sc},
                ensure_ascii=False, indent=2), encoding="utf-8")
            print(" sample mismatches:", sc["sample_misses"][:5])
