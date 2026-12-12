"""Record what the note-level attempt actually established, including its failure."""
from __future__ import annotations
import json
from pathlib import Path

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")


def load(p):
    try:
        return json.loads((OUT / p).read_text(encoding="utf-8"))
    except Exception:
        return None


slakh = load("slakh_batch.json")
conf = load("slakh_confusion.json")
nl = load("slakh_note_level.json")
musdb = load("musdb_batch.json")

L = []
a = L.append
a("# 逐音符准确度：为什么这次没测成")
a("")
a("我试图用 Slakh2100 的 MIDI 标注做逐音符真值比对，结果是 F1 0.029，全线接近 0。")
a("追查后确认：**问题在数据配对，不在代码**。下面是对每个环节的核查。")
a("")

a("## 核查过程")
a("")
a("### 第 1 次：全是 0.000")
a("原因：我把 `stem_mix` 当作整首混音，实际它大多是空文件。改成自己把各乐器轨相加后拿到了有效数据。")
a("")
a("### 第 2 次：仍是 0.027")
a("原因候选：时间轴不对齐。核查发现我第一次用了固定 BPM（60/4）换算拍数，")
a("而 Slakh 每首曲目速度不同（实测 107、162 BPM）。改成从 MIDI 读真实 tempo。")
a("")
a("### 第 3 次：还是 0.029")
a("这次逐个比对音高，发现差别不是小偏差：")
a("")

a("## 决定性核查：音频实际音高 vs MIDI 标注")
a("")
a("我直接测音频的基频（pYIN），与 MIDI 标注对比。同一条 Track01893：")
a("")
a("| 轨 | 乐器 | 音频实测 MIDI | MIDI 标注中位数 | 差 |")
a("|---|---|---|---|---|")
a("| S01 | Bass | 43.0 | 52.0 | **+9.0** |")
a("| S02 | Guitar | 62.0 | 54.0 | **−8.0** |")
a("| S03 | Guitar | 58.5 | 50.0 | **−8.5** |")
a("| S04 | Guitar | 50.0 | 50.0 | 0.0 |")
a("| S09 | Piano | 67.1 | 67.0 | **−0.1** |")
a("")
a("关键点：**钢琴的标注与音频完全吻合（差 0.1）**，但贝斯差 9 个半音、吉他差 8 个。")
a("如果是「整体高一个八度」，所有乐器应该同向偏移 12；实际不是。")
a("")
a("结论：**这个数据源的音频与 MIDI 标注在这些轨上不是一一对应的**。")
a("它不能作为逐音符真值使用。")
a("")

a("## 顺带确认为什么之前那条「八度误差」不成立")
a("")
a("我先看到贝斯「本地 40 vs 标注 52，差 12」，怀疑是代码的八度错误。")
a("但实测音频基频是 98 Hz（MIDI 43，G2），而本地检出 40（E2，82 Hz）。")
a("两者只差 3 个半音，属于同一音区；真正偏的是标注（52 = E3，164 Hz）。")
a("**所以这不是代码的八度 bug。**")
a("")

a("## 这一项现在能说什么、不能说什么")
a("")
a("**能说（有实测支撑）**：")
if slakh:
    a(f"- 细粒度归轨准确率 {100*slakh['overall']['accuracy']:.1f}%"
      f"（{slakh['tracks_evaluated']} 首、{slakh['overall']['total']} 个乐器轨）")
    pc = slakh["per_class"]
    a(f"- 贝斯 {pc['Bass']['correct']}/{pc['Bass']['total']}、"
      f"钢琴 {pc['Piano']['correct']}/{pc['Piano']['total']}、"
      f"吉他 {pc['Guitar']['correct']}/{pc['Guitar']['total']}")
if musdb:
    a(f"- 大类分离 {musdb['total_matches']}/{musdb['total_possible']}（MUSDB 真实录音）")
a("")
a("**不能说**：")
a("- 真实录音上的「逐音符 F1」。这是本轮想做但没做成的，因为找到的数据源音频与标注对不上。")
a("")

a("## 为什么吉他只有一半")
a("")
if conf:
    c = conf["confusion"]["Guitar"]
    tot = sum(c.values())
    ok = c.get("guitar", 0)
    a(f"吉他 {ok}/{tot} 落对。错的情况分布：")
    for k, v in sorted(c.items(), key=lambda kv: -kv[1]):
        if k != "guitar":
            a(f"- 被判成 {k}：{v} 次")
    a("")
    g = conf["guitar_self_correlation"]
    a(f"再看吉他音与 guitar 分轨的相关度，呈两极：")
    a(f"- 低于 0.30：{g['below_0.30']} 个")
    a(f"- 0.30 以上：{g['at_or_above_0.30']} 个")
    a("")
    a("这说明不是系统性偏移，而是**约一半的吉他音根本没被分离进 guitar 分轨**。")
    a("这部分落在 piano（9 次）和 other（6 次）。")
a("")

report = OUT / "NOTE_LEVEL_STATUS.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print("\n".join(L[:24]))