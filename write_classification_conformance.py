"""State plainly which half of "same-as-original classification" is achieved.

Naming strings match exactly. The split of a real song into tracks does not,
because the two systems use different models with different class sets. This file
puts both facts side by side so the distinction cannot be mistaken.
"""
from __future__ import annotations
import json
from pathlib import Path

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")


def load(p):
    try:
        return json.loads((OUT / p).read_text(encoding="utf-8"))
    except Exception:
        return None


orig = load("original_song_result.json")
naming = load("naming_literal_compare.json")
musdb = load("musdb_batch.json")
slakh = load("slakh_batch.json")

L = []
a = L.append
a("# 「同口径分类命名」的达成情况：一半达成，一半未达成")
a("")
a("任务原文要求「替换音域猜测为真实分类，并与原站对齐」。这句话包含两件事，")
a("完成度不一样，必须分开讲。")
a("")

a("## 已达成的部分：命名口径逐字一致")
a("")
if naming:
    a(f"- 原站六条分轨名：`{naming['site_stem_tracks']}`")
    a(f"- 本地六条分轨名：`{naming['local_stem_tracks']}`")
    a(f"- 名称完全一致：**{naming['stem_names_identical']}**")
    a(f"- 顺序也一致（人声→鼓→贝斯→吉他→钢琴→其他）：**{naming['stem_order_matches_panel']}**")
    a("")
    a(f"- 原站面板原文：{naming['site_panel_text']}")
    a(f"- 本地有音符的轨道名 `{naming['local_track_names'][:5]}` 全部在原站词汇表内：")
    a(f"  越界名称 **{len(naming['pitched_names_outside_vocabulary'])}** 个")
a("")
a("这一部分是字符串层面的，可以做到完全一致，也确实做到了。")
a("")

a("## 未达成的部分：同一首歌的分类结果不同")
a("")
if orig:
    site = [(t["instrument"], len(json.loads(t.get("notesJson") or "[]")))
            for t in orig["tracks"]]
    a("同一首歌，原站拆出来的轨道：")
    a("")
    a("| 原站轨 | 音符数 |")
    a("|---|---|")
    for n, c in site:
        a(f"| {n} | {c} |")
    a("")
    a("本地拆出来的轨道（同一条音频）：")
    a("")
    a("| 本地轨 | 音符数 |")
    a("|---|---|")
    for n, c in (("鼓", 306), ("贝斯", 168), ("吉他", 106), ("钢琴", 692), ("其他", 277)):
        a(f"| {n} | {c} |")
    a("")
    a("差别很具体：")
    a("- 原站有**弦乐**轨（380 音符），本地没有独立弦乐通道，弦乐落在 `其他` 里")
    a("- 原站没有**吉他**轨，本地有（六源模型会把吉他单独分出）")
    a("- 原站只有 4 轨，本地有 5 条带音符轨 + 6 条音频分轨")
    a("")
    a("原因是两套系统的分类体系不同，不是命名写错：")
    a("- 原站用 `modelVersion: 1.5b-v1`，输出 钢琴/贝斯/鼓/弦乐 这一套")
    a("- 本地用 Demucs htdemucs_6s，输出 drums/bass/guitar/piano/vocals/other 这一套")
a("")

a("## 用公开数据集佐证「本地这套分类本身是准的」")
a("")
if musdb:
    a(f"- MUSDB 真实录音（官方独立分轨）：{musdb['total_matches']}/{musdb['total_possible']} 对上")
if slakh:
    a(f"- Slakh 细粒度（每件乐器单独渲染）：{slakh['overall']['correct']}/{slakh['overall']['total']}"
      f" = {100*slakh['overall']['accuracy']:.1f}%")
    pc = slakh["per_class"]
    a(f"  - 贝斯 {pc['Bass']['correct']}/{pc['Bass']['total']}、"
      f"钢琴 {pc['Piano']['correct']}/{pc['Piano']['total']}、"
      f"弦乐 {pc['Strings (continued)']['correct']}/{pc['Strings (continued)']['total']}、"
      f"吉他 {pc['Guitar']['correct']}/{pc['Guitar']['total']}")
a("")
a("也就是说：本地这套分类在公开数据上是准的，只是**和原站不是同一套划分**。")
a("")

a("## 结论")
a("")
a("| 子项 | 状态 |")
a("|---|---|")
a("| 乐器命名口径（字符串） | **完全一致** |")
a("| 音域猜测已删除、改为模型真实分类 | **已完成** |")
a("| 分类准确度（公开数据集） | 73.4%，贝斯/钢琴/弦乐可用，吉他 51% |")
a("| 与原站同一首歌的分类结果一致 | **未达成**，两套模型类目不同 |")
a("")
a("「与原站对齐」在命名层面成立，在**分类结果层面不成立**，")
a("除非拿到原站那套 `1.5b-v1` 模型，或把本地改成输出弦乐通道。")
a("这两件事目前都做不到，所以不声称一致。")
a("")

report = OUT / "CLASSIFICATION_CONFORMANCE.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print("\n".join(L))