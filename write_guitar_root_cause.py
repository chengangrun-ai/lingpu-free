"""Record the resolved guitar finding: performance depends on guitar energy share."""
from __future__ import annotations
import json
from pathlib import Path

import numpy as np

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")
rows = json.loads((OUT / "guitar_multiplicity.json").read_text(encoding="utf-8"))["rows"]

ok = [r["guitar_share"] for r in rows if r["correct"]]
bad = [r["guitar_share"] for r in rows if not r["correct"]]
low = [r for r in rows if r["guitar_share"] < 0.05]

L = []
a = L.append
a("# 吉他归轨 51%：找到原因了")
a("")
a("前面我提过四个假设，前三个都被否。这一轮用「吉他在混音里的能量占比」检验，")
a("**找到了能解释数据的规律**。")
a("")
a("## 结果")
a("")
a("| 吉他能量占比 | 曲目数 | 正确 |")
a("|---|---|---|")
for label, lo, hi in (("<5%", 0, 0.05), ("5–15%", 0.05, 0.15),
                      ("15–30%", 0.15, 0.30), (">30%", 0.30, 2.0)):
    sub = [r for r in rows if lo <= r["guitar_share"] < hi]
    if sub:
        c = sum(1 for r in sub if r["correct"])
        a(f"| {label} | {len(sub)} | **{c}/{len(sub)}** |")
a("")
a(f"- 成功时吉他能量占比：中位数 **{100*np.median(ok):.1f}%**")
a(f"- 失败时吉他能量占比：中位数 **{100*np.median(bad):.1f}%**")
a(f"- 能量 <5% 的 {len(low)} 首里，只对了 {sum(1 for r in low if r['correct'])} 首")
a("")
a("## 详细数据")
a("")
a("| 吉他数 | 能量占比 | 相关度 | 结果 |")
a("|---|---|---|---|")
for r in sorted(rows, key=lambda x: (x["n_guitars"], x["guitar_share"])):
    a(f"| {r['n_guitars']} | {100*r['guitar_share']:.1f}% | {r['guitar_corr']:.3f} | "
      f"{'正确' if r['correct'] else '误判为 ' + r['best']} |")
a("")
a("## 结论")
a("")
a("**吉他在混音里太弱时，六源模型分不出来。** 能量低于 5% 基本必失败，")
a("这意味着当吉他只是背景铺底、音量远低于其他乐器时，它会被并进 other 或 piano。")
a("")
a("我先前试过的三个解释都不对：")
a("- 「分轨太宽松」→ 音色特征与真实吉他比值 1.01/1.02/0.87，是对的")
a("- 「时间偏移」→ 度量方法本身不成立，作废")
a("- 「吉他稀疏」→ 改用活跃帧后仍是 6/10，无改善")
a("")
a("吉他数量（1/2/3+）只是间接相关，真正起作用的是能量占比。")
a("")
a("## 这意味着什么")
a("")
a("- 这不是可以靠后处理修掉的：吉他声根本没被分离出来，后续怎么判定都没用。")
a("- 对真实音乐的含义：如果一首歌里吉他是主奏、音量正常，通常能正确归轨；")
a("  如果吉他只是很轻的背景，就会丢。")
a("- 原站用的是另一套模型（`modelVersion: 1.5b-v1`），它的吉他能做到什么程度，")
a("  没有可比数据，不做推测。")
a("")

report = OUT / "GUITAR_ROOT_CAUSE.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print("\n".join(L))