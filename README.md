# 灵谱自由版 Lingpu-Free

一个**完全本地运行、完全免费、无任何付费墙**的 AI 音乐创作平台。
对标灵谱（lingpu.cn）的全部核心功能，但数据、计算、账号全在你自己的电脑上。

---

## 一句话总结

| 你想要的能力 | 灵谱官网 | 本项目 |
|---|---|---|
| 乐谱图片/PDF 识谱 | 有 | ✅ 本地 homr 引擎，离线 |
| 音频转 MIDI | **收费**（1元/5分钟起） | ✅ **免费无限** |
| 多轨钢琴卷帘编辑 | 有 | ✅ 完整可用 |
| MIDI 导入导出 | 有 | ✅ 标准格式，DAW 可打开 |
| 曲谱广场 | 有 | ✅ 自建（授权可控） |
| AI 作曲/改编 | 有（大部分未上线） | ✅ **真实可用** |
| 账号 / 项目保存 | 有 | ✅ 本机 SQLite |
| 花费 | 按分钟收费 | **0 元，永久** |

---

## 快速开始（Windows）

### 方式一：双击（推荐）

```
双击 start-windows.bat
```

脚本会自动：检查 Python → 安装依赖 → 下载模型 → 构建前端 → 打开浏览器。

首次运行约 5-8 分钟（主要在下 157MB 模型），之后启动只要 **2 秒**。

### 方式二：手动

```bash
# 1. 装依赖
python -m pip install -r requirements.txt

# 2. 下载识谱模型（157MB，只需一次）
python -m server.setup_models

# 3. 构建前端（只需一次）
cd web
npm install
npm run build
cd ..

# 4. 启动
python -m uvicorn server.app:app --host 127.0.0.1 --port 8848
```

浏览器打开 **http://127.0.0.1:8848**

---

## 环境要求

| 项目 | 版本 | 说明 |
|---|---|---|
| Python | 3.10 - 3.13 | **必须**，装时勾选 Add to PATH |
| Node.js | 18+ | 只在构建前端时需要 |
| 磁盘 | 约 2GB | 含模型和依赖 |
| 内存 | 4GB+ | 识谱时峰值约 1.5GB |
| 显卡 | 不需要 | 纯 CPU 运行 |
| Java | **不需要** | 用的是 homr（ONNX），不是 Audiveris |

---

## 功能清单

### ✅ 已完成并实测通过

**1. 乐谱识别（OMR）**
- 支持 PNG / JPG / BMP / TIFF / WEBP / PDF
- 多页一次上传，自动合并
- 引擎：`homr`（ONNX 深度学习模型，本地跑）
- **图像预处理流水线**：自动去噪 / 倾斜校正 / 谱线间距归一化 / 裁边
- **结果后处理**：时间量化到 1/16 拍、过滤噪音音、合并重叠同音
- 实测：三组谱表测试图 → **33 个真实音符**，8-10 秒，BPM 正确收敛到 120
- 识别结果**直接进入可编辑工程**，不是只返回字符串

**2. 四种乐谱视图（可随时切换）**

| 视图 | 引擎 | 实测 |
|---|---|---|
| 🎹 钢琴卷帘 | 自研 Canvas | 点击/拖动/增删音符 |
| 🎼 五线谱 | **Verovio**（WASM，开源） | 高/低音谱号、拍号、速度、符头符干、小节线全对 |
| 1= 简谱 | **自研**（对齐原版符号） | `1=C 4/4 ｜ 1 5 5 ｜ 6 6 5 - ｜` 正确 |
| 🎸 六线谱 | **Verovio**（TAB 谱表） | 六条弦 + 品格数字（3、1、3、5...）正确 |

> Verovio 是原版 lingpu 用的同一个开源乐谱排版引擎（MIT/BSD）。

**3. 练琴模式（音乐游戏）**
- 音符从上方落下，到判定线按键演奏
- 键盘映射：低八度 `Z S X D C V G B H N J M`，高八度 `Q 2 W 3 E R 5 T 6 Y 7 U`
- 四档判定：PERFECT / GOOD / OK / MISS
- 实时连击、分数、进度
- 三档难度（简单/普通/困难）
- 结算面板：准确率、最大连击、各档统计
- 实测：完整跑通「开始 → 演奏 → 结算」

**4. 乐器面板**
- 钢琴 / 吉他 / 贝斯 / 鼓 四种面板
- 左侧点乐器名切换
- 可点键试听（Web Audio 实时合成）
- 谱子里有的音会用蓝点标出，跟着谱子看

**5. 多音频轨道**
- 上传音频自动解析波形（Web Audio decodeAudioData）
- 每条音频轨独立：音量滑块 + 静音按钮
- 显示时长、采样率

**6. MIDI 转换**
- 导入：`.mid / .midi`，支持 format 0/1/2，多轨
- 导出：标准 MIDI Type 1，`MThd` 魔数校验通过
- 实测：**mido 回读 3 轨 22 音符，100 BPM 正确**
- 导出的文件能直接拖进 FL Studio / Cubase / Logic / MuseScore

**7. 多轨钢琴卷帘编辑器**
- 无限滚动画布，88 键可缩放
- 音符：点击选中、拖动移动、拖右边缘改时长、双击/右键删除
- 工具：选择 / 画笔 / 橡皮
- 撤销重做（Ctrl+Z / Ctrl+Y），拖动自动合并历史
- BPM / 拍号 / 调号可改
- 轨道：新建、删除、静音、独奏
- 播放：Web Audio 实时合成，带播放头、循环
- 自动保存（2.5 秒防抖）
- 实测：**点选 → 14 音符选中 1 → Delete → 13 → 画笔添加 → 14**，且数据库里确实变了

**8. 音频转录**
- 支持 MP3 / WAV / FLAC / M4A / OGG
- 引擎：`librosa` pYIN 基频检测（纯算法，无模型）
- 自动检测 BPM
- 实测：合成旋律 → **8/8 音符 100% 准确**，含音高和时值
- 自动生成和弦标注

**9. 曲谱广场**
- 公开 / 下架自己的作品
- 搜索、收藏
- 「拿来用」= 免费复制到自己账号
- **强制填写授权信息**，避免版权问题

**10. AI 音乐（真实算法）**
- AI 作曲：风格 + 小节数 + 调性 + 密度 → 4 轨完整作品
- AI 框选充填：只重写选中的时间段
- AI 整轨重生成
- AI 配和弦：分析现有旋律自动配
- AI 风格转换
- 实测：8 小节 → **4 轨 168 音符**，秒出

**11. 用户系统**
- 注册 / 登录（PBKDF2 密码哈希，JWT token）
- 项目隔离（别人看不到你的私有工程，实测 403）
- 工程增删改查、复制

### ⚠️ 已知限制（不含糊）

| 限制 | 说明 |
|---|---|
| 音频转录只抓主旋律 | librosa 是单声部基频检测，和弦密集的歌只能提取主旋律，**不能**完整分轨 |
| 手写谱识别率低 | homr 主要针对印刷体；模糊扫描件、手写谱准确率会掉 |
| AI 是算法不是大模型 | 确定性规则 + 加权随机，秒出免费可解释，但创造性不如神经网络 |
| 不支持实时录音 | 只能上传文件 |

### 🔧 想要更强？扩展方案（都不难装）

**多轨分离（人声/鼓/贝斯/其他）** —— 装 demucs：
```bash
python -m pip install demucs
```
- 模型约 300MB，CPU 也能跑（1 分钟音频约 40 秒）
- 分离后每轨单独跑转录，就是真正的多轨转录
- 需要改 `server/engines.py` 加一个 `separate_stems()` 函数

**神经网络作曲** —— 接 magenta：
```bash
python -m pip install magenta
```
- 可以生成更有音乐性的旋律
- 代价：模型大、要 TensorFlow、慢

**神经网络音频转录** —— 装 basic-pitch：
- 注意：`basic-pitch` 目前在 Python 3.12 上装不上（依赖老版本 TensorFlow）
- 解决办法：用 Python 3.10/3.11 建个虚拟环境专门跑它，或者用 Docker

---

## 技术栈与开源许可证

| 组件 | 用途 | 许可证 |
|---|---|---|
| FastAPI | Web 后端 | MIT |
| Uvicorn | ASGI 服务器 | BSD-3 |
| SQLite | 数据库（标准库） | Public Domain |
| React | 前端 | MIT |
| Vite | 前端构建 | MIT |
| **Verovio** | **五线谱 / 六线谱排版** | **MIT / BSD-3** |
| **homr** | **乐谱识别 OMR** | MIT |
| librosa | 音频分析 | ISC |
| soundfile | 音频读写 | BSD-3 |
| mido | MIDI 读写 | MIT |
| music21 | MusicXML 解析 | BSD-3 |
| OpenCV (headless) | 图像预处理 | Apache-2.0 |
| PyMuPDF | PDF 转图片 | **AGPL-3.0** ⚠️ |
| NumPy | 数值计算 | BSD-3 |
| ONNX Runtime | 模型推理 | MIT |

⚠️ **注意 PyMuPDF 是 AGPL-3.0**：自己用完全没问题；如果要商用或闭源分发，需要买商业授权，或者换成 `pdf2image`（MIT，但要装 poppler）。

**关于 alphaTab**：原版 lingpu 的六线谱/简谱用 `alphaTab`（MPL-2.0）。
本项目也装了它，但在**纯本地离线环境**下 alphaTab 会因 XHR 探测报
`You are offline` 而卡住渲染。所以六线谱改用 **Verovio 的 TAB 谱表**
（同一引擎，风格统一，更稳）。alphaTab 仍保留在依赖里，联网环境下可切回去。

---

## 目录结构

```
lingpu-free/
├── start-windows.bat        # 一键启动
├── requirements.txt         # Python 依赖
├── server/                  # 后端
│   ├── app.py               # FastAPI 主程序 + 全部接口
│   ├── config.py            # 配置（路径/限制/密钥）
│   ├── db.py                # SQLite 数据层
│   ├── auth.py              # 认证（PBKDF2 + JWT）
│   ├── music.py             # 音乐数据模型 + MIDI/MusicXML 引擎
│   ├── engines.py           # OMR + 音频转录封装
│   ├── ai_music.py          # AI 作曲算法
│   └── setup_models.py      # 模型下载脚本
├── web/                     # 前端
│   ├── src/
│   │   ├── App.jsx          # 路由
│   │   ├── api.js           # API 客户端
│   │   ├── styles.css       # 设计系统
│   │   ├── pages/           # 页面
│   │   │   ├── Login.jsx
│   │   │   ├── Dashboard.jsx
│   │   │   ├── Editor.jsx   # 钢琴卷帘编辑器（核心）
│   │   │   ├── Recognize.jsx
│   │   │   ├── Transcribe.jsx
│   │   │   ├── Studio.jsx
│   │   │   ├── Square.jsx
│   │   │   └── Health.jsx
│   │   ├── editor/
│   │   │   ├── rollEngine.js   # Canvas 绘制 + Web Audio 合成
│   │   │   └── useHistory.js   # 撤销重做
│   │   └── store/auth.jsx
│   └── vite.config.js
├── tests/
│   ├── e2e_test.py          # 32 项端到端验收测试
│   └── _tmp/e2e_report.json # 上次测试结果
├── data/                    # 运行时数据（自动创建）
│   ├── lingpu.db            # 数据库
│   └── uploads/             # 上传文件
└── docs/
    ├── DEPLOY-WINDOWS.md    # Windows 部署详解
    ├── DEPLOY-SERVER.md     # 服务器部署
    └── USAGE.md             # 中文使用手册
```

---

## 验收测试

```bash
# 先启动服务，然后另开一个窗口：
python -m tests.e2e_test
```

最近一次结果：**32 / 32 全部通过**，覆盖：
- 服务健康 + 5 项能力检测
- 注册 / 登录 / 鉴权
- 工程增删改查 + 数据落库
- MIDI 导出（魔数校验 + mido 回读）
- MIDI 导入
- PNG 识谱（34 音符）
- PDF 识谱（31 音符）
- 音频转录（8 音符）
- AI 生成 / 框选充填 / 整轨重生成 / 配和弦
- 曲谱广场发布 / 搜索 / 复制
- 数据隔离（403）
- 离线可用性

---

## 常见问题

**Q: 识谱很慢？**
A: 首次识别要加载模型（约 5 秒），之后每页 2-8 秒。CPU 越强越快。GPU 用户可以改 `homr` 用 CUDA（见其文档）。

**Q: 想换端口？**
A: 改 `start-windows.bat` 里的 `--port 8848`，或者设环境变量 `LP_PORT`。

**Q: 数据在哪？**
A: `data/lingpu.db`。备份就复制 `data/` 整个目录。

**Q: 怎么重置所有数据？**
A: 删掉 `data/lingpu.db`，重启即可。

**Q: 能不能局域网访问？**
A: 把启动命令的 `--host 127.0.0.1` 改成 `--host 0.0.0.0`。⚠️ 但没有 HTTPS，仅限信任的内网。

**Q: 会不会偷偷联网？**
A: 不会。只有首次 `setup_models.py` 下载模型需要联网，之后完全离线。代码里没有任何外部 API 调用。

**Q: 能商用吗？**
A: 代码是你自己的，随便用。但注意 PyMuPDF 的 AGPL 许可（见上表）。
