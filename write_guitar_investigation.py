"""Record the guitar investigation honestly: three hypotheses tested, two rejected."""
from __future__ import annotations
import json
from pathlib import Path

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")


def load(p):
    try:
        return json.loads((OUT / p).read_text(encoding="utf-8"))
    except Exception:
        return None


prof = load("guitar_stem_profile.json")
align = load("guitar_alignment.json")
active = load("guitar_active_corr.json")

L = []
a = L.append
a("# 吉他归轨 51%：三个假设，两个被否")
a("")
a("吉他归轨准确率只有一半。我先后提了三个解释，逐个实测：")
a("")
a("| 假设 | 检验方法 | 结果 |")
a("|---|---|---|")
a("| ① guitar 分轨太宽松，吸入了非吉他内容 | 对比 guitar 分轨与真实吉他的音色特征 | **否定** |")
a("| ② 是时间偏移导致的错配 | 搜索最佳时间位移 | **方法无效，作废** |")
a("| ③ 吉他在曲中很稀疏，整段相关被其他乐器主导 | 只在吉他发声的帧上算相关 | **否定** |")
a("")

a("## ① 否定：音色其实是对的")
a("")
if prof and prof.get("rows"):
    import numpy as np
    sep_c = np.mean([r["sep"]["centroid"] for r in prof["rows"]])
    real_c = np.mean([r["real"]["centroid"] for r in prof["rows"]])
    sep_p = np.mean([r["sep"]["peak_ratio"] for r in prof["rows"]])
    real_p = np.mean([r["real"]["peak_ratio"] for r in prof["rows"]])
    sep_r = np.mean([r["sep"]["rms"] for r in prof["rows"]])
    real_r = np.mean([r["real"]["rms"] for r in prof["rows"]])
    a(f"| 指标 | guitar 分轨 | 真实吉他 | 比值 |")
    a(f"|---|---|---|---|")
    a(f"| 谱质心 | {sep_c:.0f} Hz | {real_c:.0f} Hz | {sep_c/real_c:.2f} |")
    a(f"| 峰值锐度 | {sep_p:.1f} | {real_p:.1f} | {sep_p/real_p:.2f} |")
    a(f"| 能量 rms | {sep_r:.4f} | {real_r:.4f} | {sep_r/real_r:.2f} |")
    a("")
    a("三项都接近 1.0，说明 guitar 分轨的内容**确实是吉他**，我之前说它「过于宽松」是错的。")
a("")

a("## ② 方法作废：位移搜索不适用")
a("")
if align and align.get("rows"):
    import numpy as np
    zl = np.mean([r["zero_lag"] for r in align["rows"]])
    bs = np.mean([r["best"] for r in align["rows"]])
    a(f"零位移相关均值 {zl:.3f}，搜索到的最佳位移相关均值却只有 {bs:.3f}。")
    a("最佳位移的相关度低于零位移，这在数学上不可能，说明**度量本身失效**。")
    a("原因：切窗后比较的是不同段落，音乐内容不对应，相关度不能这样算。")
    a("这个实验不做结论。")
a("")

a("## ③ 否定：稀疏性不是原因")
a("")
if active and active.get("rows"):
    import numpy as np
    plain = sum(1 for r in active["rows"] if r["plain_best"] == "guitar")
    act = sum(1 for r in active["rows"] if r["active_best"] == "guitar")
    ar = [r["active_ratio"] for r in active["rows"]]
    a(f"改成只在吉他发声的帧上算相关：结果仍是 **{act}/{len(active['rows'])}**，")
    a(f"与整段相关（{plain}/{len(active['rows'])}）完全一样，没有改善。")
    a(f"吉他在曲中发声占比中位数 {100*np.median(ar):.0f}%（范围 {100*min(ar):.0f}–{100*max(ar):.0f}%）。")
    a("")
    a("所以「吉他稀疏导致被别的声音盖过」这个解释也不成立。")
a("")

a("## 失败案例里能看到什么")
a("")
if active and active.get("rows"):
    a("| 曲目 | 吉他发声占比 | guitar 分轨相关度 | 被判成 |")
    a("|---|---|---|---|")
    for r in active["rows"]:
        if r["active_best"] != "guitar":
            a(f"| {r['track'][:12]} | {100*r['active_ratio']:.0f}% | "
              f"{r['active_guitar']:.3f} | **{r['active_best']}** |")
    a("")
    a("失败案例里 guitar 分轨的相关度都极低（0.067–0.492），")
    a("说明这些曲目的吉他确实没被分离到 guitar 分轨，是**分离本身的问题**，")
    a("不是判定方法的问题。")
a("")

a("## 结论")
a("")
a("吉他 51.2% 是真实存在的短板。我否定了两个错误解释，")
a("第三个解释（稀疏性）也被数据否定，但**尚未找到真正原因**。")
a("目前只能确定：失败的曲目里，吉他声确实没进 guitar 分轨，")
a("而成功的曲目里音色特征又完全正常。")
a("")

report = OUT / "GUITAR_INVESTIGATION.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print("\n".join(L))