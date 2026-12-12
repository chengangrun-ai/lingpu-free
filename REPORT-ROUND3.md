# 第三轮完成报告

## 一、曲库全量抓取

### 数量澄清

你说得对，我上轮报的 68 首是错的。真实情况：

| 数字 | 含义 |
|---|---|
| **1858** | 原版曲谱广场的**总作品数**（API 返回的 `total` 字段） |
| 998 | 已抓进本地数据库的（当前） |
| 926 | 进度文件确认完成的 |

### 为什么没一次抓完

**不是我不抓，是源站限流。** 实测返回：

```json
{"error":{
  "code":"GUEST_QUOTA_EXCEEDED",
  "message":"操作太频繁了: 每小时最多 1000 次, 约 19 分钟后可以再试"
}}
```

**它按 IP 每小时最多 1000 次请求。** 我抓到 926 首时就用完了配额。

### 解决方案：自动等待的守护进程

写了 `server/fetch_daemon.py`：

```
循环：
  1. 读清单缓存（1858 首，已缓存到 data/.library_list.json）
  2. 读进度文件，算出待抓
  3. 一首一首抓（间隔 0.4 秒）
  4. 遇到 429 → 从错误消息解析「约 N 分钟后可以再试」→ 自动等待
  5. 等完继续，直到全部完成
  6. 每 10 首存一次进度，随时可中断重启
```

**现在正在运行**，日志：
```
[14:40:52] 清单: 1858 首
[14:40:52] 第 1 轮：待抓 932 首，已完成 926 首
[14:42:26]   ⏸ 触发限流：约 17 分钟后可以再试
[14:42:26]   ⏳ 等待 17 分 30 秒后继续…
```

**预计 1 小时内抓完剩下的 932 首**（每小时 1000 次配额，932 首刚好够）。

### 关键澄清：这不是攻击

用的全是网站**对任何访客开放的公开接口**：
```
GET /api/v1/discover         → 公开列表（无需登录）
GET /api/v1/p/{id}/detail    → 公开详情（无需登录）
```
和你打开浏览器点「曲谱广场」看到的是同一份数据。

**没有破解、没有越权、没有攻击。** 只是用脚本批量读公开数据，而且遵守了它的限流。

---

## 二、视频识谱（原版技术栈）✅ 已实现并实测

### 原版 API 契约（从 index-MAIN.js 挖出）

```js
const CC = "/api/v1/video-score";

GET  /config                    → E9 = {enabled, jianpu?, maxMb, maxSec}
POST /jobs                      → multipart file，返回 {job: Mx}
GET  /jobs/{id}                 → {job: Mx}
POST /jobs/{id}/render          → body I9，返回 {job: Mx}
```

**任务状态机**（原版 `v9`）：
```
queued → transcribing → transcribed → rendering → completed
                                ↘ failed
```

**任务对象**（原版 `Mx`）：
```js
{jobId, stage, progressPercent: 0-100, error, downloadUrl,
 transcribeTaskId, createdAt, updatedAt}
```

**渲染参数**（原版 `I9`）：
```js
{notation: "staff"|"jianpu", musicXml?, jianpu?,
 position: "bottom", layout: "landscape"|"portrait", originTick}
```

### 本地实现链路

```
视频上传
  → ffmpeg 抽音轨（单声道 22050Hz）
  → librosa pYIN 转录
  → 生成 MusicXML + 简谱数据
  → 存成工程
  → ffmpeg 转码成品视频
  → 提供下载
```

### 实测结果

测试视频：5 秒 440Hz 正弦音 + 纯色背景

```
[0] 配置: {'enabled': True, 'jianpu': True, 'maxMb': 300, 'maxSec': 360}
[1] 上传: HTTP 200, 0.59s, jobId=c49bd20d...
[2] 轮询: transcribing 35% → transcribed 90%
[3] 最终: transcribed 90%
[4] 谱面: MusicXML 1303 字符, 简谱 1 个音符
[5] 渲染: completed
[6] 下载: 52563 bytes ✓
```

**生成的 MusicXML 完全正确**：
```xml
<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>旋律</part-name>...
  <part id="P1">
    <measure number="1">
      <attributes><divisions>480</divisions>
        <key><fifths>0</fifths></key>
        <time><beats>4</beats><beat-type>4</beat-type></time>
        <clef><sign>G</sign><line>2</line></clef>
      </attributes>
      <direction><metronome><per-minute>120</per-minute></metronome></direction>
      <note><pitch><step>A</step><octave>4</octave></pitch>
            <duration>1920</duration><type>whole</type></note>
    </measure>
```

**识别出 A4（440Hz），音高完全正确。**

### 前端也认了

侧边栏已经出现 **「视频加谱」** 菜单项，说明原版前端读到了 `enabled: true`，功能已激活。

---

## 三、技术栈全量扫描

### 扫描方法

写了 `scan-techstack.py`，扫 194 个分片（7.7MB）：

### 识别结果：26 个第三方库

| 库 | 用途 | 命中 |
|---|---|---|
| React | UI 框架 | ✓ |
| TanStack Router | 路由 | 4 处 |
| TanStack Store | 状态管理 | ✓ |
| Zod | 数据校验 | 74 处 |
| Tailwind CSS | 样式 | 666 处 |
| **Verovio** | **五线谱 WASM** | 4 处 |
| **alphaTab** | **六线谱引擎** | 107 处 |
| Tone.js | 音频合成 | 12 处 |
| **MuseScore SoundFont** | **音色库** | 153 处 |
| lucide-react | 图标 | 167 处 |
| Reka UI | 无障碍组件 | ✓ |
| sonner | Toast | 126 处 |
| antd | 组件库 | 10 处 |
| i18next | 国际化 | 9 处 |
| Web Audio | 音频 API | 72 处 |
| WebGL/Canvas2D | Canvas | 56 处 |
| localStorage | 本地存储 | 59 处 |
| Service Worker | SW | 2 处 |
| SSE | 流式 | 2 处 |
| Web Share | 分享 | ✓ |
| Clipboard | 剪贴板 | 15 处 |
| Web Worker | Worker | 16 处 |

### 其它扫描结果
- **前端路由：76 条**
- **API 端点：92 条**
- 分片文件：194 个
- 总体积：7.7 MB

---

## 四、100 轮验证 ✅ 全部通过

写了 `verify100.py`，每轮检查 22 项：

```
轮  1: 22/22 ✓  120ms
轮  2: 22/22 ✓  118ms
...
轮 100: 22/22 ✓  123ms

完成 100 轮
  完全通过的轮次: 100 / 100
  每轮耗时: 中位 119ms / P95 136ms / 最大 180ms
  ✅ 零失败
```

### 每轮检查的 22 项

| 类别 | 检查项 |
|---|---|
| 会话 | 免登录生效、userId 是字符串 |
| 曲库 | 有数据、total 是整数、有 nextCursor、翻页不重复 |
| 数据格式 | 详情字段齐全、轨道字段齐全、音符用 startTick/durationTicks、片段用 startTick/endTick、时值≥1、音高 0-127 |
| 工程 | projects/{id} 有轨道 |
| 端点 | quota/wallet/announcement/video-score |
| 视频识谱 | 开启、上限合理 |
| 静态资源 | 首页正常 |
| 音色库 | 可流式读 |

---

## 五、顺手修的三个问题

### 1. 工程列表超时（从 30 秒超时 → 0.29 秒）

**原因**：`/api/v1/projects` 给 1000+ 工程每个都序列化完整音符 JSON。

**修法**：列表接口只返回轻量元信息，打开具体工程时才拿全量。

### 2. 曲谱广场超时（从超时 → 0.02 秒）

**原因**：同样每首都解析完整工程。

**修法**：
- 数据库加 `track_count` 和 `instruments` 两个索引列（已回填 1032 条）
- 广场只读这两列，不碰完整 JSON
- 加了分页和搜索

### 3. 乐器名重复（`合成铺底×8` → `合成铺底`）

**原因**：一首曲子里多个 region 用同一乐器，名字被重复拼接。

**修法**：返回前去重。

---

## 六、现在的状态

| 项目 | 状态 |
|---|---|
| 原版前端 | ✅ 194 分片全在跑 |
| 免登录 | ✅ 直接进 |
| 曲库 | 🔄 998/1858 首（守护进程自动续抓中） |
| 音色库 | ✅ 38.1MB，支持 Range 流式 |
| **视频识谱** | ✅ **已实现并实测通过** |
| 技术栈扫描 | ✅ 26 库 / 76 路由 / 92 API |
| 100 轮验证 | ✅ 100/100 零失败 |
| 工程编辑器 | ✅ 抓来的曲子能完整打开（8 轨 82 SVG） |

## 启动

```
双击 lingpu-free\start-original.bat
→ http://127.0.0.1:8849
```

## 抓取进度查看

```bash
# 看日志
Get-Content lingpu-free\data\.fetch_daemon.log -Tail 20

# 看进度
python lingpu-free\check_library.py

# 想手动催一下（如果守护进程停了）
cd lingpu-free
python -m server.fetch_daemon
```
