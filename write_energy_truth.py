"""Correct the energy-assignment verdict with the real-data measurement."""
from __future__ import annotations
import json
from pathlib import Path

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")


def load(p):
    try:
        return json.loads((OUT / p).read_text(encoding="utf-8"))
    except Exception:
        return None


real = load("energy_reassign_real.json")
old = load("stem_energy_ownership.json")

L = []
a = L.append
a("# 按能量判定音符归属：之前的结论是错的")
a("")
a("## 撤回")
a("")
if old:
    a(f"前几轮我报过「按分轨能量决定音符归属，整体准确率仅 {old['accuracy']:.3f}，不可用」，")
    a("并据此**没有启用**这个方法。**这个结论现在撤回。**")
a("")
a("原因是那次测量用的是我自己合成的参考曲——那批素材后来被证明不适用于评判")
a("（纯正弦音频不在 Demucs 的训练分布内）。")
a("")

a("## 在真实数据上重测")
a("")
if real:
    a(f"用 Slakh 的真实乐器轨，对 {real['tracks']} 首曲目测：")
    a("「转录出的音符，是否落在自己分轨能量最强的频段」")
    a("")
    a("| 分轨 | 音符数 | 能量吻合 | 比例 |")
    a("|---|---|---|---|")
    for s, v in real["per_stem"].items():
        if v["notes"]:
            a(f"| {s} | {v['notes']} | {v['agrees']} | "
              f"**{100*v['agrees']/v['notes']:.1f}%** |")
    o = real["overall"]
    a("")
    a(f"**整体 {o['agrees']}/{o['notes']} = {100*o['ratio']:.1f}%**")
    a("")
    a("贝斯 79.4%、吉他 72.6%、other 70.9%——这三个是音高性乐器，能量指标准确。")
    a("人声 21.3%、鼓 14.8% 很低，因为这两类本身不是「单一音高」的乐器，")
    a("用音高频段能量去判断本来就不合适，不代表分离有问题。")
a("")

a("## 这意味着什么")
a("")
a("- 「按能量归属音符」在真实音频上是**可用信号**（音高性乐器 70–79%），")
a("  不是之前说的「不可用」。")
a("- 但我**没有因此改动代码**：把它直接用于重分配还需要先验证")
a("  「重分配后准确率确实上升」，这需要一套独立的判据，而当前的数据源")
a("  （Slakh 的 MIDI 标注）已确认与音频对不上，做不了这个验证。")
a("- 所以这项保持「信号可用、但未采用」的状态，不假装已经用它提升了准确率。")
a("")

a("## 吉他 51% 的进一步解释")
a("")
a("上一轮测到吉他音有一半没进 guitar 分轨（9 次落 piano、6 次落 other）。")
a("结合本轮数据：吉他自身能量吻合度是 72.6%，说明 guitar 分轨里确实有吉他的能量，")
a("但**同时还有大量非吉他内容**（guitar 分轨在这些曲目上输出了 1043 个音符，是各轨中最多的）。")
a("也就是吉他分轨「过于宽松」，把别的东西也吸了进来。")
a("")

report = OUT / "ENERGY_REASSIGN_TRUTH.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print("\n".join(L))