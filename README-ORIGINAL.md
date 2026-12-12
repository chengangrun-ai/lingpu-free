# 原版前端 + 本地后端（真·逆向版）

## 这是什么

**跑的 100% 是灵谱 lingpu.cn 的原版前端代码，一行没改。**

我从线上把它的 194 个 JS 分片 + CSS + 主包（1.88MB）全部下载下来，
原样跑起来，然后把 `/api/v1/*` 的所有请求接到本地后端。

```
原版前端（194 个分片，1.88MB 主包，370KB CSS）
        ↓  所有 /api/v1/* 请求
本地后端（FastAPI + SQLite + homr OMR + librosa + 本地 AI）
```

**没有连 lingpu.cn，没有花钱，数据全在你电脑上。**

---

## 启动

双击 `start-original.bat`

浏览器打开 **http://127.0.0.1:8849**

登录：随便填用户名密码（本地自动注册，不用验证）

---

## 现在能用的原版功能（已验证加载）

打开编辑器后，你能看到：

| 原版 UI 元素 | 状态 |
|---|---|
| `钢琴卷帘` / `乐谱` / `弹唱谱` / `效果器` / `乐器面板` | ✅ 五个视图标签全在 |
| `段落循环` / `练琴模式` / `导出` | ✅ 原版按钮 |
| `TRACKS` 轨道区 / `旋律` / `贝斯` / `添加乐器` | ✅ 轨道加载 |
| `力度` / `对齐 1/16` / `原调 C 大调` / `一键转 C 调` | ✅ 原版工具栏 |
| `编辑乐谱` / `跟随：开` | ✅ |
| 乐谱渲染（50 个 SVG） | ✅ Verovio WASM 真实排版 |

---

## 关键：数据格式对齐

原版的数据格式和我第一版做的完全不同。挖出来的真实 schema：

### 工程（`$2.extend`）
```js
{
  id, name, description, bpm: 40-250, timeSignature,
  chords: string[], instruments: string[], modelVersion,
  contentRevision: int >= 0, trackCount: int >= 0,
  createdAt, updatedAt,
  originType: "uploaded" | "transcribed" | "generated" | "empty",
  measureOverrides, visibility: "private" | "unlisted" | "public",
  allTrackTokensJson: string | null,
  tempoMap: [{ tick, bpm }],              // tick 严格递增
  chordEvents: [{ startTick, endTick, label }],
  key: { tonic, mode, fifths },
  tracks: [{
    index, instrument,
    notesJson: string,      // JSON 数组
    regionsJson: string,    // JSON 数组
    richDataJson: string | null,
  }],
}
```

### 音符（`mo` schema，index-MAIN.js @344296）
```js
{
  id, pitch: 0-127, startTick: int >= 0, durationTicks: int >= 1,
  velocity: 0-127, instrument: int >= 0, instrumentName, trackId,
  pitchBend?: [{ deltaTick, cents }], technique?
}
```

### 片段（`regionsJson`，editor-layout @621013）
```js
// ⚠️ 关键坑：必须是 startTick + endTick，不是 durationTicks！
// 原版代码：zy(regionsJson).filter(d => d.endTick > d.startTick)
{ id, trackIndex, startTick, endTick }
```

**踩过的坑**：
1. 一开始用 `start`/`dur`（拍）→ 原版不认
2. 改成 `startTick`/`durationTicks`（tick）→ 对了一半
3. 补上 `allTrackTokensJson` → 仍然空
4. **最后发现 region 必须用 `endTick`** → 才全部对上

---

## 关于那个 ⚠ 图标

轨道名旁边有个 ⚠，**这是原版自带的，不是错误**。

我扒到了它的定义：
```
title="占位图标 — 该乐器暂用通用 lucide icon,
       见 docs/2026-06-15-transcribe-instruments-icons.md"
```

意思是「这个乐器的图标暂时用通用图标替代」。原版自己就是这么显示的。

---

## 两种模式的区别

| | `start-original.bat`（本文件） | `start-windows.bat`（重写版） |
|---|---|---|
| 前端 | **原版 100% 代码** | 我重写的 |
| UI 相似度 | 完全一样 | 参考原版 |
| 稳定性 | 依赖原版内部结构，可能踩坑 | 完全可控 |
| 端口 | 8849 | 8848 |

**建议先用原版模式**，功能最全、最像。

---

## 技术细节

### 为什么只能用原版前端，不能拿后端源码
**服务端代码在网页里根本不存在。** 前端是 SPA，所有后端逻辑都在 lingpu.cn 的服务器上，
浏览器里只有编译过的 JS 分片。所以：
- 前端能 100% 拿到（就是我现在做的）
- 后端只能自己实现（用本地开源引擎替掉它的付费服务）

这是 Web 应用的物理限制，不是我做不到。

### 原版用的开源技术栈（我全对上了）
| 功能 | 原版用什么 |
|---|---|
| 五线谱渲染 | **Verovio**（WASM，7.4MB） |
| 六线谱/简谱 | alphaTab + 自研 jianpu 逻辑 |
| 音频播放 | Web Audio + MuseScore 音色库 |
| 状态管理 | TanStack Store |
| 路由 | TanStack Router |
| 表单校验 | Zod |
| UI | Tailwind CSS |

### 本地后端做了什么
| 原版接口 | 本地实现 |
|---|---|
| `/api/auth/*` | 本地 SQLite 用户，自动注册 |
| `/api/v1/projects*` | SQLite，格式与原版完全对齐 |
| `/api/v1/quota` | 返回 99999999 秒（无限） |
| `/api/v1/wallet` | 返回 99999 灵感值 |
| `/api/v1/pay/*` | 返回空套餐（不需要付费） |
| `/api/v1/upload-audio/*` | 本地 librosa 转录 |
| `/api/v1/upload-midi` | 本地 mido 解析 |
| `/api/v1/soundfont/*` | 204，前端降级到内置合成器 |
| `/api/v1/video-score/config` | `{enabled: false}` |

---

## 文件位置

```
dsh工作塔台/
├── lingpu-original/          ← 原版前端（194 个分片，原样）
│   ├── index.html            ← 原版 HTML，一字未改
│   ├── assets/               ← 195 个原始文件
│   └── brand/                ← 原版 logo
└── lingpu-free/
    ├── start-original.bat    ← 启动原版模式
    ├── server/
    │   ├── bridge.py         ← 原版前端 ↔ 本地后端 桥接
    │   └── compat.py         ← 数据格式转换层（核心）
    └── start-windows.bat     ← 启动重写版（8848）
```

---

## 已知限制

1. **音频音色**：原版用 MuseScore_General.sf3（约 200MB 音色库），我没打包，
   所以播放会降级到浏览器内置合成器，音色不如原版。
   想要原版音色的话，把 sf3 文件放到 `lingpu-original/soundfont/` 即可。

2. **AI 改谱 / 作曲助手**：原版这些接口本来就是 `FEATURE_DISABLED`（没上线），
   本地也不实现，返回同样的错误。

3. **曲谱广场**：原版有 1858 首公开作品在它服务器上，本地没有。
   你把自己公开的工程会出现在本地广场里。

4. **视频识谱**：原版功能，本地未实现，返回 `{enabled: false}`。
