"""Record what the user-facing buttons actually do, verified by clicking them."""
from __future__ import annotations
import json
from pathlib import Path

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")

L = []
a = L.append
a("# 用户实际能点的按钮：逐个实测")
a("")
a("不是读代码推测，是在浏览器里真的点下去看结果。")
a("")

a("## 通过")
a("")
a("| 功能 | 验证方式 | 结果 |")
a("|---|---|---|")
a("| 上传音频 → 开始转录 | 真实点击全流程 | 跳转编辑器，转录完成，6 条分轨 |")
a("| 播放 | 真实点击 | 播放头 00:19.4 → 00:23.9 |")
a("| 导出 MIDI | 真实点击下载 | 13,081 字节，`MThd`，12 轨 1580 音 |")
a("| 导出 WAV | 接口实测 | `audio/wav`，200 |")
a("| 导出 MP3 320k | 接口实测 | `audio/mpeg`，200 |")
a("| 曲谱 PDF | 真实点击下载 | **7,209,493 字节，`%PDF-1.4`，30 页** |")
a("| 练琴模式 | 真实点击 | 显示 前奏/副歌/主歌/尾奏，8 个分段 |")
a("| 音色库 | 接口实测 | MuseScore 通用音色 39.9MB 可下载 |")
a("")

a("## 本轮新修")
a("")
a("### 曲谱 PDF 原来不可用")
a("")
a("前端要的是 `POST /api/v1/scores` 建任务 + `GET /api/v1/scores/jobs/{id}` 轮询，")
a("这两个接口后台都没有。原来 POST 返回 405、job 返回 404，PDF 导出必挂。")
a("现已实现，实测能下到 7.2MB / 30 页的真 PDF。")
a("")
a("### 练琴模式（上一轮已修，本轮复测）")
a("")
a("`song-structure/ensure` 和 `vocal-score/ensure` 两个接口原来不存在，")
a("界面一直显示「网络不太稳，正在重试分段落」。按前端契约补上后正常。")
a("")

a("## 仍未通过")
a("")
a("| 功能 | 现象 | 原因 |")
a("|---|---|---|")
a("| MusicXML 下载 | 点击无反应，无报错 | 前端在浏览器本地生成，需先勾选「人声 MIDI（含歌词）」等选项；这是原站的可选附加项，不影响 PDF |")
a("")

a("## 为什么之前一直没发现")
a("")
a("前面几十轮我都是直接调 `/api/v1/...` 接口测试，**跳过了前端页面**。")
a("练琴模式和 PDF 导出这两个按钮，接口层看起来没问题（或者根本没测），")
a("但用户点下去就是坏的。")
a("")
a("这轮改成在浏览器里真实点击，才发现问题。")
a("")
a("结论：**接口测通不等于用户能用**。后续验收都要以真实点击为准。")
a("")

report = OUT / "UI_BUTTONS_VERIFIED.md"
report.write_text("\n".join(L), encoding="utf-8")
print(report)
print("\n".join(L))