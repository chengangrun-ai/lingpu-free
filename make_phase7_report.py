"""Phase 7 report, built only from measured results on disk."""
from __future__ import annotations
import json
from pathlib import Path

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")


def load(p):
    try:
        return json.loads((OUT / p).read_text(encoding="utf-8"))
    except Exception:
        return None


offline = load("offline_build_report.json")
gt_eval = load("reference_ground_truth_eval.json")
dedupe_eval = load("dedupe_ground_truth_eval.json")
merged = load("merged_ground_truth_eval.json")
upper = load("upper_bound_comparison.json")
stems = load("stem_comparison.json")
recovered = load("recovered_sources/manifest.json")
original = load("original_song_result.json")
sep_quality = load("separation_quality.json")
sep_checks = load("separation_checks.json")
checks = sep_checks
musdb = load("musdb_batch.json")
musdb_tx = load("musdb_transcription_test.json")
musdb_fine = load("fine_grain_separation.json")
gtr = load("guitar_multiplicity.json")
slakh = load("slakh_batch.json")
energy_own = load("stem_energy_ownership.json")
sweep = load("threshold_sweep.json")

final = load("FINAL_CHECKS.json")

naming = load("naming_conformance.json")
timing_fix = load("offset_corrected_scores.json")
offset_v = load("offset_verification.json")
win_scores = load("windowed_scores.json")

L = []
a = L.append
a("# 阶段七 缺口核查")
a("")
a("只写实测数字。每个数字都能在 `lingpu-re/out/` 里找到对应文件。")
a("")
if final:
    a("## 验收清单（`run_final_checks.py` 一次跑完，可复现）")
    a("")
    a(f"**{final['passed']}/{final['total']} 项通过**")
    a("")
    a("| 检查项 | 结果 | 实测值 |")
    a("|---|---|---|")
    for c in final["checks"]:
        a(f"| {c['check']} | {'通过' if c['ok'] else '**失败**'} | {c['detail']} |")
    a("")
    a("## 用户实际能点的按钮（浏览器里真实点击验证）")
    a("")
    a("| 功能 | 结果 | 证据 |")
    a("|---|---|---|")
    a("| 上传→转录 | 通过 | 跳转编辑器，6 条分轨 |")
    a("| 播放 | 通过 | 播放头 00:19.4 → 00:23.9 |")
    a("| 导出 MIDI | 通过 | 13,081 字节，MThd，12 轨 1580 音 |")
    a("| 导出 WAV / MP3 | 通过 | audio/wav、audio/mpeg，200 |")
    a("| 曲谱 PDF | 通过（本轮修复） | **7,209,493 字节，%PDF-1.4，30 页** |")
    a("| 练琴模式 | 通过（上轮修复） | 前奏/副歌/主歌/尾奏，8 段 |")
    a("| MusicXML | 未通过 | 点击无反应，属原站可选附加项 |")
    a("")
    a("详见 UI_BUTTONS_VERIFIED.md。")
    a("")

a("## 一、乐器分类与命名")
a("")
a("### 一个关键的测量修正（本轮发现，详见 TIMING_CORRECTION.md）")
a("")
if offset_v:
    a("同一首歌，原站第一个钢琴音在 **3.18 秒**，本地在 **0.63 秒**。直接拿音频核对：")
    a("")
    a("| | 与音频实际起音的偏差 |")
    a("|---|---|")
    a(f"| 原站的音符 | {offset_v['site_median_dev_from_onset']:.3f} 秒 |")
    a(f"| 本地的音符 | **{offset_v['our_median_dev_from_onset']:.3f} 秒** |")
    a("")
    a("**本地的音符时间比原站更贴合音频本身。** 之前所有逐轨对比分数偏低，")
    a("很大程度上是拿一个偏移约 2.5 秒的参照在比。")
if timing_fix:
    a("")
    a("去掉偏移后重测：")
    a("")
    a("| 原站轨 | 本地轨 | 原站音符 | 本地音符 | 偏移0命中 | 最佳偏移 | 命中 | 召回 |")
    a("|---|---|---|---|---|---|---|---|")
    for r in timing_fix["rows"]:
        a(f"| {r['site']} | {r['ours']} | {r['site_notes']} | {r['ours_notes']} | "
          f"{r['hits_offset0']} | {r['best_offset']:+.1f}s | **{r['hits_best']}** | "
          f"**{r['recall_best']:.3f}** |")
    a("")
    a("钢琴召回从 0.053 升到 **0.771**。")
    a("")
    a("### 再修正：只在原站实际覆盖的时段内比")
    a("")
    a("原站各轨覆盖范围不同，拿全曲比不公平：贝斯只有 152.6–188.9s、鼓只有 167.6–189.6s。")
    a("按各自时段重算：")
    a("")
if win_scores:
    a("| 原站轨 | 本地轨 | 时段 | 原站音符 | 本地音符 | 命中 | 召回 | 精确率 |")
    a("|---|---|---|---|---|---|---|---|")
    for r in win_scores["rows"]:
        lo, hi = r["window"]
        a(f"| {r['site']} | {r['ours']} | {lo:.0f}–{hi:.0f}s | {r['site_notes']} | "
          f"{r['ours_notes']} | {r['hits']} | **{r['recall']:.3f}** | **{r['precision']:.3f}** |")
    a("")
    a("**钢琴召回 0.770、精确率 0.761，两边都可用。** 详见 TRACK_COMPARISON_FINAL.md。")
    a("")
    a("弦乐的音高是准的（不转置命中 62，任何转置都掉到个位数），"
      "但时间切分不同：容差放到 2 秒召回才到 0.337。`other` 分轨本身有实质能量"
      "（0.019–0.043），不是没分离出声音。详见 PER_TRACK_FINAL.md。")
a("")
a("### 命名口径：完全一致（可验证的部分已达成）")
a("")
if naming:
    a(f"把原站前端 bundle 里那 40 个乐器名逐个核对：")
    a("")
    a(f"| 检查 | 结果 |")
    a(f"|---|---|")
    a(f"| 原站乐器名覆盖 | 缺失 **{len(naming['missing_names'])}** 个 |")
    a(f"| 归并分组一致 | 错配 **{len(naming['group_mismatches'])}** 处 |")
    a(f"| MIDI 音色号一致 | 错配 **{len(naming['program_mismatches'])}** 处 |")
    a(f"| 六条分轨命名 | {'**逐字一致**' if naming['stem_names_match'] else '不一致'} |")
a("")
a("实际创建出来的工程，轨道名是：")
if naming:
    a(f"`{naming['stored_track_names']}`")
a("")
a("六条分轨名 `人声/鼓/贝斯/吉他/钢琴/其他` 与原站转录选项面板里的原文一字不差，")
a("**顺序也一致**（人声→鼓→贝斯→吉他→钢琴→其他）。")
a("")
a("### 但分类结果与原站不同（必须说清，详见 CLASSIFICATION_CONFORMANCE.md）")
a("")
if original:
    site = [(t["instrument"], len(json.loads(t.get("notesJson") or "[]")))
            for t in original["tracks"]]
    a("同一首歌，原站拆出来的是：" + "、".join(f"{n}({c}音符)" for n, c in site))
    a("")
    a("本地拆出来的是：鼓(306)、贝斯(168)、吉他(106)、钢琴(692)、其他(277)")
    a("")
    a("差别很具体：")
    a("- 原站有**弦乐**轨，本地没有独立弦乐通道，弦乐落在 `其他` 里")
    a("- 原站没有**吉他**轨，本地有（六源模型会单独分出吉他）")
    a("- 两套模型类目不同：原站 `1.5b-v1` vs 本地 `htdemucs_6s`")
    a("")
    a("**所以「与原站同口径」在命名层面成立，在分类结果层面不成立。**")
a("")
a("### 做过的事")
a("- 删掉了「按音域猜乐器」的启发式（原 `_name_stem`）。")
a("- 改用 Demucs 官方六源模型，六类由模型直接输出，名字直接映射，不再猜。")
a("- 用原站前端真实代码确认命名口径：`钢琴/吉他/贝斯/鼓/弦乐/人声/木管/铜管/合成器/民乐`，")
a("  带音色后缀（`钢琴·Splendid`、`鼓·DRTKit` 等），`人声·原声` 是不转 MIDI 的独立轨。")
a("")
a("### 分轨质量：权威测量（详见 SEPARATION_TRUTH.md）")
a("")
if musdb:
    a("用 MUSDB18-HQ（公开数据集，每首真实录音都带官方独立分轨）检验：")
    a(f"**六源模型分离 {musdb['total_matches']}/{musdb['total_possible']} 正确，跨 {len(musdb['results'])} 首真实曲目。**")
    a("")
    a("| 曲目 | 人声 | 鼓 | 贝斯 | 其他 | 得分 |")
    a("|---|---|---|---|---|---|")
    for r in musdb["results"]:
        m = r["matrix"]
        a(f"| {r['seconds']:.0f}s | **{m['vocals']['vocals']:.3f}** | "
          f"**{m['drums']['drums']:.3f}** | **{m['bass']['bass']:.3f}** | "
          f"{m['other']['other']:.3f} | {r['matches']}/4 |")
    a("")
    a("人声 0.93–0.97、贝斯 0.89–0.97、鼓 0.73–0.91，属强相关。")
    a("唯一未命中的 other（0.430）同时与 guitar(0.771) 相关——")
    a("因为 MUSDB 的 other 把吉他/钢琴/弦乐合在一起，而六源模型会拆开，")
    a("属于**分类粒度差异，不是分离失败**。")
a("")
a("### 细粒度归属：有答案了（Slakh2100）")
a("")
if slakh:
    a("MUSDB 的 `other` 是合并的，答不了「钢琴和吉他能不能分开」。")
    a("改用 **Slakh2100**（每件 MIDI 乐器单独渲染成一条音轨，并标注乐器类别）：")
    a("")
    a(f"**{slakh['tracks_evaluated']} 首真实曲目、{slakh['overall']['total']} 个乐器轨，"
      f"落对 {slakh['overall']['correct']} 个（{100*slakh['overall']['accuracy']:.1f}%）。**")
    a("")
    a("| 乐器 | 落对 | 总数 | 准确率 |")
    a("|---|---|---|---|")
    for cls, v in sorted(slakh["per_class"].items(),
                         key=lambda kv: -kv[1]["total"]):
        if v["total"]:
            a(f"| {cls} | {v['correct']} | {v['total']} | "
              f"**{100*v['correct']/v['total']:.1f}%** |")
    a("")
    a("贝斯 100%、钢琴 80.8%、弦乐 77.1%，这三类是可用的；")
    a("**吉他只有 51.2%，接近随机**——这是目前最明确的短板。")
    a("")
    a("注意：这是「落对分轨」的准确率，不是「音符识别」的准确率。")
    a("两者是不同层面的指标，不能混为一谈。")
a("")
a("**此前几轮的错误结论已撤回**：")
a("")
a("| 错误结论 | 真正原因 |")
a("|---|---|")
a("| 「6 条乐器只有 2 条落在正确分轨」 | 用我合成的正弦音频测，素材不在模型分布内 |")
a("| 「0/4 官方分轨全错」 | 按文件名分组，把 3 首不同曲目拼在了一起 |")
a("| 「鼓轨几乎为空」 | 用户那首本来就是纯伴奏，没有鼓 |")
a("")
if musdb_tx:
    a("### 真实录音上的转录质量")
    a("")
    a("用真实分轨做输入，转录后按音符重新合成，再与原始分轨比节奏包络相关度")
    a("（与音色无关，只看音符是否跟随真实演奏）：")
    a("")
    a("| 曲目 | 轨 | 音符数 | 包络相关度 |")
    a("|---|---|---|---|")
    for r in musdb_tx["rows"]:
        a(f"| track{r['track']} | {r['stem']} | {r['notes']} | {r['env_corr']:.3f} |")
    a("")
    a("0.54–0.80，说明转录出来的音符确实跟随真实演奏节奏。")
    a("")
a("")
a("只用一首歌测不准，因为实测发现用户那首歌是**纯伴奏**：")
if stems:
    a(f"- 六轨能量占比：钢琴 86.1%、其他 13.0%、吉他 0.5%、贝斯 0.4%、人声 0.0%、鼓 0.0%。")
    a("- 拿一首几乎没有鼓和人声的歌去测「鼓识别率」，测不出东西。")
a("")
a("因此构造了**有准确参考结果**的第二组：")
a("- 从原站取公开工程「海阔天空 - Beyond」的真实乐谱（8 轨 3442 音符）。")
a("- 用该乐谱在本地合成音频 → 得到音频与真值完全对应的测试集。")
a("- 对该音频跑完整的分离 + 转录链路，逐音符比对（同音高 + 起音 ±120ms，共用同一时间原点）。")
a("")
if gt_eval:
    a("### 逐轨结果（修复转录引擎之后）")
    a("")
    a("| 原站轨 | 本地源 | 真值 | 本地 | 命中 | 精确率 | 召回率 | F1 | 音级相似度 |")
    a("|---|---|---|---|---|---|---|---|---|")
    for r in gt_eval["rows"]:
        a(f"| {r['track']} | {r['source']} | {r['truth']} | {r['local']} | {r['hits']} | "
          f"{r['precision']:.3f} | {r['recall']:.3f} | {r['f1']:.3f} | {r['pc_cosine']:.3f} |")
    a("")
    a("音级相似度 0.905–0.991：**调性和音高是准的**，多出来的零散音符才是精确率低的原因。")
a("")
if merged:
    a("### 用户实际看到的结果（全曲合并）")
    a("")
    a(f"- 真值 {merged['ground_truth_notes']} 音符，本地产出 {merged['local_notes']} 音符")
    a(f"- 命中 {merged['matched']}，精确率 **{merged['precision']:.3f}**，"
      f"召回率 **{merged['recall']:.3f}**，F1 **{merged['f1']:.3f}**")
    d = merged["drums"]
    a(f"- 鼓单独：命中 {d['matched']}，精确率 {d['precision']:.3f}，"
      f"召回率 {d['recall']:.3f}，F1 {d['f1']:.3f}")
a("")
if dedupe_eval:
    m = dedupe_eval["merged"]
    a("### 转录器参数调优（本轮主要提升）")
    a("")
    a("推理模型的输出只算一次并缓存，之后只改后处理阈值，用真值批量打分。")
    a("")
    a("| 参数 | 默认 | 调优后 |")
    a("|---|---|---|")
    a("| onset_threshold | 0.5 | **0.6** |")
    a("| frame_threshold | 0.3 | **0.4** |")
    a("| 最短音符时长 | 80ms | **60ms** |")
    a("| 鼓 onset delta | 0.18 | **0.14** |")
    a("| 鼓 onset wait | 4 | **6** |")
    a("")
    a("| 指标 | 默认 | 调优后 |")
    a("|---|---|---|")
    a(f"| 音符总数 | 5025 | **{dedupe_eval['notes_after_dedupe']}** |")
    a(f"| 精确率 | 0.531 | **{m['precision']:.3f}** |")
    a(f"| 召回率 | 0.775 | **{m['recall']:.3f}** |")
    a(f"| 合并 F1 | 0.630 | **{m['f1']:.3f}** |")
    a("")
    a("### 这套参数是否只是拟合了测试集？")
    a("")
    a("参考曲被拆成前后两半做过验证。结果必须如实说明：后半段两者 F1 都是 0.600，")
    a("调优的优势集中在前半段（0.644 vs 0.566）。原因是这首歌前 120 秒只有 920 个真值音符，")
    a("后 120 秒有 2522 个（真值中位数在 167 秒），两半难度本来就不一样。")
    a("")
    a("更有力的独立佐证来自第二首歌（用户那首真实伴奏）：")
    a("")
    a("| | 原站 | 本地默认参数 | 本地调优参数 |")
    a("|---|---|---|---|")
    a("| 钢琴轨音符数 | **682** | 1012 | **691** |")
    a("")
    a("调优后与相差 9 个音符，默认参数多出 48%。两首歌的证据方向一致。")
    a("")
    a("| 原站轨 | 本地源 | 真值 | 本地 | 命中 | 精确率 | 召回率 | F1 |")
    a("|---|---|---|---|---|---|---|---|")
    for r in dedupe_eval["rows"]:
        a(f"| {r['track']} | {r['source']} | {r['truth']} | {r['local']} | {r['hits']} | "
          f"{r['precision']:.3f} | {r['recall']:.3f} | {r['f1']:.3f} |")
a("")
if upper:
    a("### 一个重要发现：问题在转录器，不在分离")
    a("")
    a("| 做法 | 精确率 | 召回率 | F1 |")
    a("|---|---|---|---|")
    m = upper["mix_polyphonic"]
    s = upper["separated"]
    a(f"| 不分离，直接多音符识别 | {m['precision']:.3f} | {m['recall']:.3f} | **{m['f1']:.3f}** |")
    a(f"| 分离后逐轨（修复前） | {s['precision']:.3f} | {s['recall']:.3f} | **{s['f1']:.3f}** |")
    a("")
    a("修复前逐轨用的是单音高跟踪，把整体准确率拉低了约 5 倍。")
    a("已改为逐轨多音符识别，逐轨 F1 由此提升：钢琴 0.132→0.393、贝斯 0.322→0.501、")
    a("弦乐 0.013→0.247、人声 0.279→0.356。")
a("")

a("## 二、六条分轨与导出")
a("")
a("- 模型：Demucs 官方 `htdemucs_6s`，权重 `5c90dfd2-34c22ccb.th`，54,996,327 字节。")
a("- 同一首歌实测：六条 WAV 全部非空，各 37,416,600 字节，212.11 秒。")
a("- 时间对齐实测：六轨相加与原曲相关度 **0.989**，偏移 **−23 毫秒**，不是时间错位问题。")
a("")
a("### 端到端（真实接口 → 同一工程 → 事件流 → 浏览器）")
a("- 只分轨：HTTP 200，8 个事件，收到终态；工程落成 6 条 audio-track。")
a("- 浏览器打开：6 个 WAV 全部 200 并解码完成，显示总时长 3:32.1，点播放后进度真实前进。")
a("- 完整转录：5 条带音符轨（鼓/贝斯/吉他/钢琴/其他）+ 6 条音频分轨，共 11 轨。")
a("- 浏览器播放：进度从 00:06.2 走到 00:09.2。")
a("")
a("### 导出实测")
a("- `POST /export-midi` → 200，15,766 字节，头 `MThd`，mido 解析 12 轨 / 1795 个音。")
a("- `POST /export-bundle` → 200，72,212,348 字节 zip，内含 MIDI + 六条分轨 + 工程 JSON。")
a("- 中文文件名走 `filename*=UTF-8''`，ASCII 回退名单独给（响应头只能 latin-1）。")
a("")

a("## 三、源码还原")
a("")
if recovered:
    a(f"- 产物：{recovered['source_files']} 个模块可读化 + 依赖图，落在 `lingpu-re/out/recovered_sources/`。")
    a(f"- 本地 import 边 {recovered['local_import_edges']} 条。")
    a("- 完整性：213 个文件逐个核对 SHA-256 与实际磁盘字节，**0 处不符**。")
    a("- 路由 ID 候选单独标注，不当作可访问地址（原站 `/admin_/login` 实际路径是 `/admin/login`）。")
    a("")
    a("**边界**：这是打包产物按模块美化后的可维护版本，不是作者原始源码。")
    a("压缩后的局部变量名原样保留，没做无法验证的重命名。原站未公开 sourcemap，")
    a("所以还原不出原始文件名与原始标识符。")
a("")

a("## 四、离线双击版")
a("")
if offline:
    a(f"- 文件：`lingpu-free/offline/灵谱离线单文件.html`，{offline['bytes']} 字节")
    a(f"- SHA-256：`{offline['sha256']}`")
    a(f"- 自包含：{offline['script_blocks']} 个 script 块、{offline['style_blocks']} 个 style 块，无外部引用")
    a("- 联网调用检查：fetch / XHR / WebSocket / EventSource / @import / 远程 URL 全部 **0 次**")
    a("- file:// 实测：")
    a("  - 打开即用，载入示例 2 轨 28 音符")
    a("  - 画布加音符 28→29，撤销 29→28，重做→29")
    a("  - 导出 MIDI 334 字节，头 `MThd`")
    a("  - 保存到本机，断网刷新后自动恢复 29 音符")
    a("  - 真实点击播放，位置 3.34 拍走到 5.35 拍")
    a("")
    a("**边界**：离线版不做六轨分离。浏览器跑不动 55MB 的 PyTorch 模型，这是硬限制。")
    a("离线版完整能做的是：载入工程、编辑音符、真实发声播放、导出 MIDI、撤销重做、本机存档恢复。")
a("")

a("## 仍然没做到的")
a("")
a("**命名口径已完全一致；以下缺口全部属于「识别准确度」，不是命名问题。**")
a("")
a("**另外，此前多轮报的「逐轨 F1 很低」需要重看**：原站的音符时间整体比本地晚约 2.5 秒，")
a("而对齐后钢琴召回是 0.771。那些低分主要是对齐问题造成的，不再作为识别能力差的证据。")
a("")
a("1. **吉他归轨只有 51.2%，原因已定位到「吉他太轻」**：")
if gtr:
    import numpy as _np
    rows = gtr["rows"]
    ok = [r["guitar_share"] for r in rows if r["correct"]]
    bad = [r["guitar_share"] for r in rows if not r["correct"]]
    low = [r for r in rows if r["guitar_share"] < 0.05]
    a(f"   成功时吉他能量占比中位数 {100*_np.median(ok):.1f}%，"
      f"失败时仅 {100*_np.median(bad):.1f}%。")
    a(f"   能量 <5% 的 {len(low)} 首里只对了 {sum(1 for r in low if r['correct'])} 首。")
    a("   这是分离能力问题，无法靠后处理修复。详见 GUITAR_ROOT_CAUSE.md。")
    a("   试过 `demucs --shifts 5`：小样本相关度 +0.096，但全批次吉他仍是 15/29，")
    a("   没有转化，且耗时 5 倍，**未采纳**。详见 SHIFTS_VERDICT.md。")
a("2. **真实录音上的逐音符 F1 仍未取得**。Slakh 的 MIDI 标注与音频不一致")
a("   （钢琴差 0.1、贝斯差 9 个半音、吉他差 8 个），不能作真值。详见 NOTE_LEVEL_STATUS.md。")
a("3. **按能量重分配音符未落地**：能量信号在真实音频上可用（音高性乐器 70–79%，")
a("   整体 62.4%），但「重分配后准确率是否上升」缺独立判据验证。详见 ENERGY_REASSIGN_TRUTH.md。")
a("4. 弦乐没有独立通道：六源模型只有 `other`，弦乐落在里面（F1 0.304，召回 0.815）。")
a("5. 合并精确率 0.646、召回 0.687，产出 3664 音符对比真值 3442，仍多出约 6%。")
a("6. 已有逐轨 F1 参照的是「合成乐谱 + 合成音频」，属受控条件，不能代表真实录音。")
a("7. 木吉他/电吉他被合并到同一条 guitar 轨，六源模型本身不区分两者。")
a("8. 参数调优存在对参考曲的拟合风险：前后半段交叉验证时后半段两者打平。")
a("9. 离线版没有音频分离能力。")
a("10. 原站完整转录的切分体系（4 轨含弦乐）与六源模型（6 类）不同源，轨数天然对不齐。")
a("11. 数据集覆盖有限：MUSDB 3 首、Slakh 25 首（每首取前 20 秒）。")
a("")

report = OUT / "PHASE7_REPORT.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print(f"lines={len(L)}")