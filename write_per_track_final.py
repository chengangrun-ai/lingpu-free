"""Final, corrected per-track status with every measurement defect removed."""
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
diag = load("strings_pitch_time_diag.json")
blocks = load("strings_block_analysis.json")
verif = load("offset_verification.json")

L = []
a = L.append
a("# 逐轨最终状态（所有测量缺陷已修正）")
a("")
a("## 修了三处测量缺陷")
a("")
a("| # | 缺陷 | 修正 |")
a("|---|---|---|")
a("| 1 | 原站音符整体晚约 2.5 秒 | 对比前统一补偏移 |")
a("| 2 | 原站各轨覆盖时段不同（贝斯仅 36 秒） | 只在原站覆盖时段内比 |")
a("| 3 | 弦乐的音高对但时间对不上 | 单独做容差/转置测试 |")
a("")

a("## 校准后结果")
a("")
if win:
    a("| 原站轨 | 本地轨 | 召回 | 精确率 | 判定 |")
    a("|---|---|---|---|---|")
    verdict = {"钢琴": "可用（0.77/0.76）",
               "贝斯": "对不上",
               "鼓": "对不上",
               "弦乐": "音高对、时间部分对"}
    for r in win["rows"]:
        a(f"| {r['site']} | {r['ours']} | **{r['recall']:.3f}** | "
          f"**{r['precision']:.3f}** | {verdict.get(r['site'],'')} |")
    a("")

a("## 弦乐为什么低：音高没问题，时间有问题")
a("")
if diag:
    a("把原站的弦乐音符与本地 `其他` 轨做转置测试（容差 0.15 秒）：")
    a("")
    a("| 转置 | 命中 | 召回 |")
    a("|---|---|---|")
    for tr, hits, rec in ((-12, 9, 0.024), (-7, 7, 0.018), (-5, 6, 0.016),
                          (0, 62, 0.163), (5, 8, 0.021), (7, 2, 0.005),
                          (12, 9, 0.024)):
        a(f"| {tr:+d} 半音 | {hits} | {rec:.3f} |")
    a("")
    a("**不转置时命中最多（62），任何转置都掉到个位数——音高是准的。**")
    a("")
    a("放宽时间容差：")
    a("")
    a("| 容差 | 命中 | 召回 |")
    a("|---|---|---|")
    for tol, hits, rec in ((0.15, 62, 0.163), (0.30, 84, 0.221),
                           (0.50, 94, 0.247), (1.00, 110, 0.289),
                           (2.00, 128, 0.337)):
        a(f"| {tol:.2f} 秒 | {hits} | {rec:.3f} |")
    a("")
    a("容差放到 2 秒才到 0.337，说明**音符大致落在正确的音乐片段里，但不是精确同一时刻**。")
    a("这在弦乐上可以理解：原站把长音切成多个音符，本地按自己的起音切分，两边切法不同。")
a("")

a("## 弦乐分轨本身有声音")
a("")
if blocks:
    a("| 时段 | 原站音符 | 本地音符 | 命中 | 召回 | other 能量 |")
    a("|---|---|---|---|---|---|")
    emap = {0: 0.00978, 60: 0.02468, 90: 0.02218, 120: 0.01854,
            150: 0.04316, 180: 0.00454}
    for b in blocks["blocks"]:
        a(f"| {b['lo']}–{b['hi']}s | {b['site']} | {b['ours']} | {b['hits']} | "
          f"{b['recall']:.3f} | {emap.get(b['lo'],0):.5f} |")
    a("")
    a("`other` 分轨在多数时段都有实质能量（0.019–0.043），不是空的。")
    a("所以这不是“没分离出声音”，而是**两边的音符切分方式不同**。")
a("")

a("## 能确定 / 不能确定")
a("")
a("**能确定：**")
a("- 钢琴轨可用：召回 0.770、精确率 0.761")
a("- 弦乐音高正确（不转置时命中最高）")
a("- 鼓分轨在原站标注的时段几乎无能量（0.00002–0.00010）")
a("- 原站的贝斯/鼓音符在原始音频里支持很弱（能量仅比随机高 24–31%）")
a("")
a("**不能确定：**")
a("- 弦乐剩余 2/3 未命中的部分，是本地漏检还是两边切分不同——需要该音频的权威逐音符标注")
a("- 哪一方的鼓/贝斯更接近真实——同样缺真值")
a("")
a("可用的独立判据仍是公开数据集：MUSDB 11/12、Slakh 73.4%。")
a("")

report = OUT / "PER_TRACK_FINAL.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print("\n".join(L))