"""Record the cascade experiment: tested, worse, not adopted."""
from __future__ import annotations
import json
from pathlib import Path

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")
c = json.loads((OUT / "cascade_test.json").read_text(encoding="utf-8"))

L = []
a = L.append
a("# 两段式分离：试过了，更差，不采纳")
a("")
a("## 想法")
a("")
a("`htdemucs_6s` 把吉他/钢琴/其他拆成三条，但吉他只有一半落对。")
a("换个思路：先跑 4 轨模型拿到更干净的 `other`，再对这个 `other` 单独跑一次 6 轨，")
a("让吉他和钢琴只跟彼此竞争。这是分离领域常见的级联做法。")
a("")
a("## 实测")
a("")
a(f"用 Slakh 的真实乐器轨做真值，{c['tracks']} 首曲目、每首取前 {int(c['segment_sec'])} 秒：")
a("")
A = c["route_a_direct"]
B = c["route_b_cascade"]
a("| 乐器 | A 直接 6 轨 | B 两段式 | 变化 |")
a("|---|---|---|---|")
for cls in ("Guitar", "Piano"):
    a_ = A.get(cls, {"correct": 0, "total": 0})
    b_ = B.get(cls, {"correct": 0, "total": 0})
    if a_["total"] or b_["total"]:
        ra = a_["correct"] / max(1, a_["total"])
        rb = b_["correct"] / max(1, b_["total"])
        a(f"| {cls} | {a_['correct']}/{a_['total']} ({ra:.3f}) | "
          f"{b_['correct']}/{b_['total']} ({rb:.3f}) | {rb-ra:+.3f} |")
a("")
ga = A.get("Guitar", {"correct": 0, "total": 1})
gb = B.get("Guitar", {"correct": 0, "total": 1})
ra = ga["correct"] / max(1, ga["total"])
rb = gb["correct"] / max(1, gb["total"])
a(f"**吉他：直接 {ra:.3f} → 两段式 {rb:.3f}，下降 {ra-rb:.3f}。钢琴也降。**")
a("")
a("## 结论")
a("")
a("不采纳。两段式不但没帮上吉他，反而略差，因为第二次分离的输入已经是减损过的音频，")
a("误差会叠加。代码保持原来的单次 6 轨分离。")
a("")
a("## 至此试过的方案")
a("")
a("| 方案 | 吉他结果 | 是否采纳 |")
a("|---|---|---|")
a("| 转录阈值调优 | 非吉他问题，但整体 F1 0.630→0.666 | 采纳 |")
a("| `demucs --shifts 5` | 15/29 → 15/29，无变化 | 不采纳 |")
a("| 按分轨能量重分配音符 | 能量信号可用（62.4%），但重分配未验证 | 未采纳 |")
a("| 换 MDX 系列模型 | MDX 只有 4 轨，没有吉他通道 | 不可行 |")
a("| 两段式级联分离 | 12/21 → 11/21，更差 | 不采纳 |")
a("")
a("五个方向里一个有效（阈值调优）、四个无效或不可行。")
a("吉他 51% 是 `htdemucs_6s` 在轻音量吉他上的能力边界，")
a("现有可获取的模型都解决不了。")
a("")

report = OUT / "CASCADE_VERDICT.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print("\n".join(L))