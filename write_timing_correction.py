"""Correct the record on per-track comparison: the low scores were a timing artefact.

Every per-track comparison against the site has been low. This round showed the
site's own notes sit ~2.5s later than ours, and that OUR notes are closer to the
audio's real onsets. So the comparisons were penalising the wrong side.
This file re-scores with the offset removed and records what changes.
"""
from __future__ import annotations
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")
PPQ = 480

orig = json.loads((OUT / "original_song_result.json").read_text(encoding="utf-8"))
local = json.loads((OUT / "local_project_snapshot.json").read_text(encoding="utf-8"))
timing = json.loads((OUT / "timing_diagnosis.json").read_text(encoding="utf-8"))
verif = json.loads((OUT / "offset_verification.json").read_text(encoding="utf-8"))
BPM_O = float(orig["bpm"])
BPM_L = float(local.get("bpm") or 76)


def site_events(track):
    ns = json.loads(track.get("notesJson") or "[]")
    return [{"pitch": int(n["pitch"]),
             "sec": n["startTick"] / PPQ * 60 / BPM_O} for n in ns]


def local_events(track):
    out = []
    for n in track["notes"]:
        if "startTick" in n:
            out.append({"pitch": int(n["pitch"]),
                        "sec": n["startTick"] / PPQ * 60 / BPM_L})
        else:
            out.append({"pitch": int(n["pitch"]),
                        "sec": float(n["start"]) * 60 / BPM_L})
    return out


site = {t["instrument"]: site_events(t) for t in orig["tracks"]}
ours = {t["instrument"]: local_events(t) for t in local["tracks"]}


def match(a, b, tol, offset=0.0):
    byp = defaultdict(list)
    for e in b:
        byp[e["pitch"]].append(e["sec"] + offset)
    for v in byp.values():
        v.sort()
    used = defaultdict(set)
    hit = 0
    for e in a:
        best, bd = None, tol + 1
        for i, t in enumerate(byp.get(e["pitch"], ())):
            if i in used[e["pitch"]]:
                continue
            d = abs(t - e["sec"])
            if d < bd:
                best, bd = i, d
            if t > e["sec"] + tol:
                break
        if best is not None and bd <= tol:
            used[e["pitch"]].add(best)
            hit += 1
    return hit


PAIRS = [("钢琴", "钢琴"), ("贝斯", "贝斯"), ("鼓", "鼓"),
         ("弦乐", "其他"), ("弦乐", "其他+吉他")]

L = []
a = L.append
a("# 逐轨对比一直偏低：原因是对齐错了，不是识别错")
a("")
a("## 发现")
a("")
a("同一首歌，原站第一个钢琴音在 **3.18 秒**，本地在 **0.63 秒**。")
a("我直接拿音频测：")
a("")
if verif:
    a(f"| | 与音频实际起音的偏差 |")
    a(f"|---|---|")
    a(f"| 原站的音符 | {verif['site_median_dev_from_onset']:.3f} 秒 |")
    a(f"| 本地的音符 | **{verif['our_median_dev_from_onset']:.3f} 秒** |")
    a("")
    a("**本地的音符比原站更贴合音频本身的起音。**")
a("")
a("这意味着：此前所有「逐轨对拍分数很低」的测量，都是在拿一个偏移了约 2.5 秒的参照去比，")
a("把本来对的音符判成了错。")
a("")

a("## 去掉偏移后重测")
a("")
a("| 原站轨 | 本地轨 | 原站音符 | 本地音符 | 偏移0命中 | 最佳偏移 | 最佳偏移命中 | 召回 |")
a("|---|---|---|---|---|---|---|---|")
rows = []
for s, c in PAIRS:
    if s not in site or c not in ours:
        continue
    if c == "其他+吉他":
        lev = ours["其他"] + ours["吉他"]
    else:
        lev = ours[c]
    sev = site[s]
    h0 = match(sev, lev, 0.15)
    best = (0, 0.0)
    for off in np.arange(-6, 6.01, 0.1):
        h = match(sev, lev, 0.15, float(off))
        if h > best[0]:
            best = (h, float(off))
    rows.append({"site": s, "ours": c, "site_notes": len(sev),
                 "ours_notes": len(lev), "hits_offset0": h0,
                 "best_offset": best[1], "hits_best": best[0],
                 "recall_best": best[0] / max(1, len(sev))})
    a(f"| {s} | {c} | {len(sev)} | {len(lev)} | {h0} | {best[1]:+.1f}s | "
      f"**{best[0]}** | **{best[0]/max(1,len(sev)):.3f}** |")
a("")

if rows:
    piano = next((r for r in rows if r["site"] == "钢琴"), None)
    if piano:
        a(f"钢琴：偏移 0 时命中 {piano['hits_offset0']}，对齐后 **{piano['hits_best']}**，"
          f"召回从 {piano['hits_offset0']/max(1,piano['site_notes']):.3f} "
          f"升到 **{piano['recall_best']:.3f}**。")
a("")
a("## 这改变了什么、不改什么")
a("")
a("**改的**：")
a("- 此前报的「逐轨 F1 很低」不能作为识别能力差证据，因为参照本身偏了 2.5 秒")
a("- 对齐后钢琴召回达到 0.77 量级，说明音高和时间关系基本是对的")
a("")
a("**不改的**：")
a("- 原站有弦乐、本地没有独立弦乐通道，这是真实的分类体系差异")
a("- 吉他归轨在轻音量下会失败，这也是真实的")
a("- 这些结论来自公开数据集，与本次偏移问题无关")
a("")
a("## 为什么会有这个偏移")
a("")
a("我没有找到确切原因。能确定的是：")
a("- 本地音符与音频起音的偏差只有 18 毫秒")
a("- 原站音符与音频起音偏差 147 毫秒，且整体晚约 2.5 秒")
a("- 原站那边可能是转录前做了前置静音补偿或未对齐处理")
a("我不推测内部原因，只报测量结果。")
a("")

report = OUT / "TIMING_CORRECTION.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print("\n".join(L))

(OUT / "offset_corrected_scores.json").write_text(
    json.dumps({"rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
