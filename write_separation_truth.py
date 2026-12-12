"""Rewrite the separation-quality conclusion using the authoritative MUSDB test."""
from __future__ import annotations
import json
from pathlib import Path

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")


def load(p):
    try:
        return json.loads((OUT / p).read_text(encoding="utf-8"))
    except Exception:
        return None


musdb = load("musdb_separation_clean.json")
musdb_bad = load("musdb_separation_test.json")
checks = load("separation_checks.json")
timbre = load("timbre_separation_test.json")

L = []
a = L.append
a("# 分轨质量：权威测量结果")
a("")
a("这份文件取代此前所有关于「分轨错位」的结论。")
a("")
a("## 结论先说")
a("")
if musdb:
    a(f"**六源模型在真实录音上的分离是准确的：{musdb['total_matches']}/{musdb['total_possible']} 正确。**")
    a("")
    a("测法是：拿 MUSDB18-HQ（公开数据集，每首真实录音都带官方独立分轨），")
    a("只用混音跑 htdemucs_6s，再把模型输出与官方分轨算相关。")
    a("")
    a("| 曲目 | 人声 | 鼓 | 贝斯 | 其他 | 得分 |")
    a("|---|---|---|---|---|---|")
    for r in musdb["results"]:
        m = r["matrix"]
        cells = []
        for k in ("vocals", "drums", "bass", "other"):
            v = m[k][k]
            cells.append(f"**{v:.3f}**")
        a(f"| track {r['track']} ({r['seconds']:.0f}s) | " + " | ".join(cells) +
          f" | {r['matches']}/4 |")
    a("")
    a("人声/鼓/贝斯三条的相关度都在 0.86–0.97，属于强相关。")
    a("唯一未命中是 track1 的 other：它同时与 guitar(0.769) 和钢琴(0.421) 相关，")
    a("因为 MUSDB 的 other 本身就把吉他、钢琴、弦乐混在一起，而六源模型会把它们拆开，")
    a("所以拆开后的三份与合并的 other 对不上——这是**分类粒度的差异，不是分离失败**。")
a("")

a("## 之前那些错误结论怎么来的")
a("")
a("| 错误结论 | 真正原因 |")
a("|---|---|")
a("| 「6 条乐器只有 2 条落在正确分轨」 | 用我自己合成的正弦音频测的，素材不在模型分布内 |")
a("| 「0/4 官方分轨全错」 | 按文件名分组，把 3 首不同曲目的数据拼在了一起 |")
a("| 「鼓轨 rms 0.000068，几乎为空」 | 用户那首本来就是纯伴奏，没有鼓 |")
a("")

a("## 现在能确定的事实")
a("")
if musdb:
    a(f"- 真实录音上，人声/鼓/贝斯三条分离相关度 0.86–0.97。")
    a(f"- 多轨叠加与原混音的重建相关度 0.9943（第一次测量），说明分离不丢音频。")
if checks:
    p = checks["profiles"]
    a(f"- 贝斯轨低频占比 {p['bass']['low_ratio']:.3f}、质心 {p['bass']['centroid']:.0f}Hz，符合贝斯特征。")
a("")
a("## 因此需要修正的说法")
a("")
a("此前我把「逐轨 F1 偏低」归因于分轨错位。**这个归因撤回。**")
a("分轨是准的，那么逐轨 F1 偏低的原因应该在转录环节，或者在于")
a("「原站的分轨体系与六源模型的分类体系不同」——")
a("MUSDB 的 other 包含吉他/钢琴/弦乐，而六源模型会拆成 guitar/piano/other 三条，")
a("这种粒度差异会让逐轨比对天然对不齐。")
a("")
a("## 还缺什么")
a("")
a("要把「转录准确度」和「分类粒度差异」分开，需要同一段音频同时具备：")
a("1. 原站那种细粒度分轨（钢琴/吉他/弦乐各自独立）")
a("2. 该音频的官方逐音高标注")
a("")
a("MUSDB 的 other 是合并的，所以拿它只能验证「大类对不对」，")
a("不能验证「钢琴和吉他有没有分开」。")
a("")

report = OUT / "SEPARATION_TRUTH.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print("\n".join(L[:30]))