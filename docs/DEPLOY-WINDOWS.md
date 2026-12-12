# Windows 部署详解

## 一、准备工作

### 1. 安装 Python

1. 打开 https://www.python.org/downloads/
2. 下载 Python 3.12（或 3.10-3.13 任意版本）
3. **安装时务必勾选** ✅ `Add python.exe to PATH`
4. 装完打开命令行验证：
   ```
   python --version
   ```
   应该显示 `Python 3.12.x`

### 2. 安装 Node.js（仅构建前端需要）

1. 打开 https://nodejs.org/
2. 下载 LTS 版本
3. 一路下一步
4. 验证：
   ```
   node -v
   npm -v
   ```

> 如果你的 `web/dist` 目录已经有构建好的文件，可以跳过 Node.js。

---

## 二、启动

### 最简单：双击 `start-windows.bat`

脚本会依次做：

1. 找 Python（自动搜索常见安装路径）
2. 检查依赖，缺就装（3-5 分钟）
3. 检查模型，缺就下（157MB，看网速）
4. 检查前端，缺就构建
5. 启动服务并打开浏览器

**首次约 5-8 分钟，之后 2 秒。**

---

## 三、手动分步执行

如果脚本出问题，可以手动来：

### 步骤 1：装 Python 依赖

```cmd
cd /d C:\Cami chan\dsh工作塔台\lingpu-free
python -m pip install -r requirements.txt
```

如果 pip 慢，换国内源：
```cmd
python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

### 步骤 2：下载识谱模型

```cmd
python -m server.setup_models
```

会从 GitHub 下载三个文件（共约 157MB）：
- `segnet_308-*.onnx`（54MB，谱线检测）
- `encoder_*.onnx`（50MB，编码器）
- `decoder_*.onnx`（45MB，解码器）

**如果 GitHub 下不动**，可以手动下载后放到对应位置：
- 下载地址：https://github.com/liebharc/homr/releases/tag/onnx_checkpoints
- 放到：`<Python安装目录>\Lib\site-packages\homr\segmentation\` 和 `...\homr\transformer\`

### 步骤 3：构建前端

```cmd
cd web
npm install
npm run build
cd ..
```

国内 npm 慢的话：
```cmd
npm config set registry https://registry.npmmirror.com
```

### 步骤 4：启动服务

```cmd
python -m uvicorn server.app:app --host 127.0.0.1 --port 8848
```

打开浏览器：http://127.0.0.1:8848

---

## 四、验证是否正常

### 1. 看状态页

打开 http://127.0.0.1:8848/health

五项能力应该全是绿色「可用」：

| 能力 | 正常状态 |
|---|---|
| 乐谱识别 OMR | ✅ ok |
| 音频转录 | ✅ ok |
| MIDI 引擎 | ✅ mido |
| MusicXML 解析 | ✅ music21 |
| AI 作曲算法 | ✅ 本地算法 |

### 2. 命令行验证

```cmd
curl http://127.0.0.1:8848/api/health
```

### 3. 跑完整验收

```cmd
python -m tests.e2e_test
```

应该看到 `总计 32 项：通过 32 / 失败 0`。

---

## 五、常见故障排查

### 问题：`python` 不是内部或外部命令

**原因**：Python 没加到 PATH

**解决**：
1. 重新运行 Python 安装包 → Modify → 勾选 Add to PATH
2. 或者用完整路径：`C:\Users\<你的用户名>\AppData\Local\Programs\Python\Python312\python.exe`

### 问题：`ModuleNotFoundError: No module named 'xxx'`

**解决**：
```cmd
python -m pip install -r requirements.txt
```

### 问题：端口 8848 被占用

**解决**：
1. 换端口：`python -m uvicorn server.app:app --port 8850`
2. 或者杀掉占用进程：
   ```cmd
   netstat -ano | findstr :8848
   taskkill /PID <进程号> /F
   ```

### 问题：识谱一直失败 / 报模型缺失

**解决**：
```cmd
python -m server.setup_models
```
看输出，如果下载失败就手动下载（见上面步骤 2）。

### 问题：`homr 不可用: No module named 'transformer'`

**原因**：homr 版本太老，或者装坏了

**解决**：
```cmd
python -m pip uninstall homr -y
python -m pip install homr==0.7.0
```

### 问题：音频转录没反应 / 报 librosa 错误

**解决**：
```cmd
python -m pip install --upgrade librosa soundfile
```

FFmpeg 已经装在系统里了，librosa 处理 MP3 需要它。如果没装：
- 下载 https://www.gyan.dev/ffmpeg/builds/
- 解压后把 `bin` 目录加到 PATH

### 问题：前端页面白屏

**解决**：
1. 按 F12 看 Console 报错
2. 重新构建：
   ```cmd
   cd web
   npm run build
   ```
3. 确认 `web/dist/index.html` 存在

### 问题：能登录但接口全 401

**原因**：token 过期或 localStorage 被清

**解决**：退出登录重新登一次。

---

## 六、数据管理

### 备份

复制整个 `data/` 目录即可。里面：
- `lingpu.db` — 数据库（用户、工程、评论）
- `uploads/` — 上传的原始文件
- `.secret_key` — JWT 密钥（丢了所有人要重新登录）

### 恢复

把 `data/` 拷回去，重启服务。

### 重置

```
del data\lingpu.db
```
重启后自动重建空数据库。

### 查看数据库

用任意 SQLite 工具（如 DB Browser for SQLite）打开 `data/lingpu.db`。

表结构：
- `users` — 用户
- `projects` — 工程（`data` 字段是完整 JSON）
- `jobs` — 任务记录
- `files` — 上传文件
- `favorites` / `comments` — 广场互动

---

## 七、局域网访问（可选）

改启动命令：
```cmd
python -m uvicorn server.app:app --host 0.0.0.0 --port 8848
```

然后其他机器访问 `http://<你的IP>:8848`。

**注意**：
- Windows 防火墙会弹窗，选「允许」
- 没有 HTTPS，密码是明文传输 —— **只在信任的内网用**
- 多人用的话记得每人注册自己的账号

---

## 八、开机自启（可选）

1. `Win + R` 输入 `shell:startup`
2. 在打开的文件夹里新建 `lingpu.bat`：
   ```cmd
   @echo off
   cd /d C:\Cami chan\dsh工作塔台\lingpu-free
   start /min python -m uvicorn server.app:app --host 127.0.0.1 --port 8848
   ```
3. 下次开机自动在后台启动（最小化窗口）

想彻底隐藏窗口的话，用 `pythonw` 代替 `python`，但这样看不到日志。
