"""Record the --shifts experiment: small-sample gain did not survive validation."""
from __future__ import annotations
import json
from pathlib import Path

import numpy as np

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")
small = json.loads((OUT / "shifts_test.json").read_text(encoding="utf-8"))["results"]
full = json.loads((OUT / "shifts_full.json").read_text(encoding="utf-8"))

L = []
a = L.append
a("# demucs --shifts：小样本有效，全批次没转化为准确率")
a("")
a("## 起因")
a("")
a("上一轮定位到：吉他能量占比 <5% 时分离失败。Demucs 有 `--shifts N` 参数")
a("（测试时多次平移取平均，通常能提升质量、代价是变慢）。我测它能不能救回这些案例。")
a("")

a("## 小样本：看起来有效")
a("")
a("挑出 4 首「吉他能量 <5% 且失败」的曲目，比对相关度：")
a("")
a("| 曲目 | 吉他能量 | shifts=0 | shifts=5 | 变化 |")
a("|---|---|---|---|---|")
for r in small:
    if r.get("sh0") is None or r.get("sh5") is None:
        continue
    a(f"| {r['track'][:12]} | {100*r['guitar_share']:.1f}% | {r['sh0']:.4f} | "
      f"{r['sh5']:.4f} | {r['sh5']-r['sh0']:+.4f} |")
valid = [(r["sh0"], r["sh5"]) for r in small
         if r.get("sh0") is not None and r.get("sh5") is not None]
if valid:
    m0 = np.mean([v[0] for v in valid])
    m5 = np.mean([v[1] for v in valid])
    a("")
    a(f"平均相关度 {m0:.4f} → **{m5:.4f}**（+{m5-m0:.4f}），"
      f"{sum(1 for a_,b_ in valid if b_>a_+0.02)}/{len(valid)} 首改善。")
a("")

a("## 全批次：没有转化为准确率")
a("")
a("把整个批次（13 首）用两套设置各跑一遍，比「落对分轨」的准确率：")
a("")
a("| 乐器 | shifts=0 | shifts=5 |")
a("|---|---|---|")
cl = sorted(set(list(full["shifts0"].keys()) + list(full["shifts5"].keys())))
for c in cl:
    x = full["shifts0"].get(c, {})
    y = full["shifts5"].get(c, {})
    xs = f"{x.get('correct',0)}/{x.get('total',0)}" if x.get("total") else "n/a"
    ys = f"{y.get('correct',0)}/{y.get('total',0)}" if y.get("total") else "n/a"
    a(f"| {c} | {xs} | {ys} |")
o = full["overall"]
a("")
a(f"整体：{o['shifts0'][0]}/{o['shifts0'][1]} = **{o['shifts0'][0]/o['shifts0'][1]:.3f}** "
  f"→ {o['shifts5'][0]}/{o['shifts5'][1]} = **{o['shifts5'][0]/o['shifts5'][1]:.3f}**")
a("")
a("**吉他仍是 15/29，一个没变。** 提升只出现在弦乐（12→14），同时另有一类掉了 1。")
a("")

a("## 结论：不采纳")
a("")
a("小样本上相关度提升了 0.096，看起来是改善；但放到全批次，")
a("**吉他的归轨准确率完全没有变化**。相关度上升不等于判定变准。")
a("")
a("而且 `--shifts 5` 的耗时是默认的 5 倍左右，拿这个代价换一个不改变结果的设置，")
a("没有意义。所以**不改代码**，保持默认。")
a("")
a("这也再次说明：吉他 51% 不是靠调分离参数能解决的，")
a("而是「吉他在混音里太轻时本身就分不出来」这个能力边界。")
a("")

report = OUT / "SHIFTS_VERDICT.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print("\n".join(L))