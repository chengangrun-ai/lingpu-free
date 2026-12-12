"""Record the final state of per-track comparison, with all corrections applied."""
from __future__ import annotations
import json
from pathlib import Path

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")


def load(p):
    try:
        return json.loads((OUT / p).read_text(encoding="utf-8"))
    except Exception:
        return None


win = load("windowed_scores.json")
energy = load("window_stem_energy.json")
verif = load("offset_verification.json")

L = []
a = L.append
a("# 逐轨对比：最终校准后的状态")
a("")
a("这份文件汇总两轮修正在后的结果，并说明每个数字的适用范围。")
a("")

a("## 修正一：时间偏移")
a("")
if verif:
    a(f"- 本地的音符与音频起音偏差 **{verif['our_median_dev_from_onset']:.3f} 秒**")
    a(f"- 原站的音符与音频起音偏差 **{verif['site_median_dev_from_onset']:.3f} 秒**")
    a("- 原站整体比本地晚约 **2.5 秒**")
    a("")
    a("所有对比都必须先补这个偏移，否则会系统性地把对的音符判成错。")
a("")

a("## 修正二：只在原站实际覆盖的时段内比")
a("")
a("原站各轨的覆盖范围并不相同，拿全曲去比不公平：")
a("")
a("| 轨 | 原站覆盖 | 本地覆盖 |")
a("|---|---|---|")
a("| 钢琴 | 3.2–202.8s | full |")
a("| 贝斯 | **152.6–188.9s** | full |")
a("| 鼓 | **167.6–189.6s** | full |")
a("| 弦乐 | 9.6–210.2s | 无对应轨 |")
a("")
a("贝斯和鼓在原站只有约 36 秒和 22 秒，其余时段根本没有音符。")
a("")

a("## 校准后的结果")
a("")
if win:
    a("| 原站轨 | 本地轨 | 时段 | 原站音符 | 本地音符 | 命中 | 召回 | 精确率 |")
    a("|---|---|---|---|---|---|---|---|")
    for r in win["rows"]:
        lo, hi = r["window"]
        a(f"| {r['site']} | {r['ours']} | {lo:.0f}–{hi:.0f}s | {r['site_notes']} | "
          f"{r['ours_notes']} | {r['hits']} | **{r['recall']:.3f}** | "
          f"**{r['precision']:.3f}** |")
    a("")
    a("**钢琴：召回 0.770、精确率 0.761，两边都可用。** 这是唯一一条可以认定「识别得不错」的轨。")
    a("")
    a("贝斯 0.128 / 鼓 0.083 / 弦乐 0.163 仍然低。")
a("")

a("## 为什么这三条低——能查到的部分")
a("")
if energy:
    a("按 10 秒一段看本地分轨在那段窗口里的能量：")
    a("")
    a("| 分轨 | 160–170s | 170–180s | 180–190s |")
    a("|---|---|---|---|")
    for k in ("drums", "bass", "piano"):
        if k in energy:
            vals = energy[k]
            a(f"| {k} | {vals[2]:.5f} | {vals[3]:.5f} | {vals[4]:.5f} |")
    a("")
    a("- **鼓分轨在那段几乎为 0**（0.00006–0.00010），没有声音可分")
    a("- 贝斯只有零星能量（0.00113–0.00679）")
    a("- 钢琴正常（0.046–0.086）")
a("")
a("再看原站那两条轨的音符位置在**原始音频**里有没有支撑：")
a("照样时段随机位置对比能量，贝斯 1.31 倍、鼓 1.24 倍。")
a("")
a("**这个数字的准确含义**：原站音符位置的能量只比随机位置高约 25–30%，")
a("不是强对应。既不能说「完全凭空」，也不能说「有明确对应」。")
a("")

a("## 能下什么结论")
a("")
a("| 陈述 | 依据 |")
a("|---|---|")
a("| 钢琴轨识别可用（召回 0.77、精确率 0.76） | 校准时段+偏移后实测 |")
a("| 贝斯/鼓/弦乐对不上原站 | 实测，且本地分轨在那段本就近乎静音 |")
a("| 原站那两条轨的音符在音频里支持很弱 | 能量比仅 1.24–1.31 倍 |")
a("| 哪一方的分类更「对」 | **无法判定**：缺少该音频的权威逐音符标注 |")
a("")
a("最后一条是关键限制：这首歌没有第三方真值，只能互相比较，")
a("而原站那两条轨本身就存疑，所以不能反过来证明本地正确或错误。")
a("真正可用的判据是公开数据集（MUSDB 11/12、Slakh 73.4%）。")
a("")

report = OUT / "TRACK_COMPARISON_FINAL.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print("\n".join(L))