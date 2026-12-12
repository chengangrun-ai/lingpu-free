# 服务器部署（Linux）

## 一、环境准备

```bash
# Ubuntu / Debian
sudo apt update
sudo apt install -y python3 python3-pip python3-venv nodejs npm ffmpeg

# CentOS / RHEL
sudo dnf install -y python3 python3-pip nodejs npm ffmpeg
```

检查版本：
```bash
python3 --version    # 需要 3.10+
node -v              # 需要 18+
```

## 二、部署

```bash
# 1. 上传代码
cd /opt
sudo mkdir -p lingpu-free && sudo chown $USER lingpu-free
# 把你的 lingpu-free 目录内容拷进去

cd /opt/lingpu-free

# 2. 建虚拟环境（推荐，避免污染系统 Python）
python3 -m venv .venv
source .venv/bin/activate

# 3. 装依赖
pip install -r requirements.txt

# 4. 下模型
python -m server.setup_models

# 5. 构建前端
cd web
npm install
npm run build
cd ..

# 6. 试启动
python -m uvicorn server.app:app --host 127.0.0.1 --port 8848
```

浏览器访问 `http://服务器IP:8848` 验证。

## 三、systemd 服务（开机自启）

创建 `/etc/systemd/system/lingpu.service`：

```ini
[Unit]
Description=Lingpu-Free AI Music Workstation
After=network.target

[Service]
Type=simple
User=www-data
Group=www-data
WorkingDirectory=/opt/lingpu-free
Environment="PATH=/opt/lingpu-free/.venv/bin"
Environment="LP_HOST=127.0.0.1"
Environment="LP_PORT=8848"
ExecStart=/opt/lingpu-free/.venv/bin/python -m uvicorn server.app:app --host 127.0.0.1 --port 8848
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

# 安全加固
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/opt/lingpu-free/data

[Install]
WantedBy=multi-user.target
```

启用：

```bash
sudo chown -R www-data:www-data /opt/lingpu-free/data
sudo systemctl daemon-reload
sudo systemctl enable --now lingpu
sudo systemctl status lingpu
```

看日志：
```bash
sudo journalctl -u lingpu -f
```

## 四、Nginx 反向代理

创建 `/etc/nginx/sites-available/lingpu`：

```nginx
server {
    listen 80;
    server_name your-domain.com;

    # 上传大文件
    client_max_body_size 250M;
    client_body_timeout 300s;

    # 识谱/转录可能跑很久
    proxy_read_timeout 1800s;
    proxy_send_timeout 1800s;

    location / {
        proxy_pass http://127.0.0.1:8848;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
    }
}
```

启用：
```bash
sudo ln -s /etc/nginx/sites-available/lingpu /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

### HTTPS（强烈建议）

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.com
```

## 五、配置项

通过环境变量调整：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `LP_HOST` | `127.0.0.1` | 监听地址，`0.0.0.0` 表示对外 |
| `LP_PORT` | `8848` | 端口 |
| `LP_MAX_AUDIO_MB` | 200 | 音频上传上限 |
| `LP_MAX_IMAGE_MB` | 40 | 图片上传上限 |
| `LP_MAX_PDF_MB` | 60 | PDF 上传上限 |
| `LP_MAX_MIDI_MB` | 20 | MIDI 上传上限 |
| `LP_MAX_OMR_PAGES` | 30 | 单次识谱最多页数 |
| `LP_MAX_TRANSCRIBE_SECONDS` | 600 | 单次转录最长音频秒数 |

## 六、性能说明

| 操作 | CPU 耗时（参考） | 内存峰值 |
|---|---|---|
| 识谱，1 页 | 3-10 秒 | ~1.5GB |
| 识谱，10 页 | 40-100 秒 | ~1.5GB |
| 音频转录，1 分钟 | 3-8 秒 | ~600MB |
| 音频转录，10 分钟 | 30-80 秒 | ~1.2GB |
| AI 生成，16 小节 | <100ms | ~50MB |
| MIDI 导出 | <50ms | ~30MB |

**单核 2GHz 的 VPS 也能跑**，只是慢。识谱是重活，建议至少 2 核 4GB。

并发：uvicorn 默认单进程。多人同时识谱会排队。想要并发可以：
```bash
python -m uvicorn server.app:app --workers 2
```
但每个 worker 都占 ~1.5GB 内存，注意机器容量。

## 七、备份

```bash
# 每天 3 点备份
crontab -e
```

加一行：
```
0 3 * * * tar czf /backup/lingpu-$(date +\%F).tar.gz -C /opt lingpu-free/data
```

## 八、安全提醒

**这个应用默认没有打算暴露到公网。**

如果一定要公网访问，至少做到：

1. ✅ 用 HTTPS（certbot）
2. ✅ 改 Nginx 加基础限流：
   ```nginx
   limit_req_zone $binary_remote_addr zone=lingpu:10m rate=10r/s;
   location /api/omr/ { limit_req zone=lingpu burst=5; proxy_pass ...; }
   ```
3. ✅ 关闭注册（改代码，或用 Nginx IP 白名单）
4. ✅ 定期备份

**不要**：
- ❌ 裸 HTTP 暴露
- ❌ 用 root 运行
- ❌ 把 `data/` 目录暴露成静态目录

## 九、Docker（可选）

如果有人需要，可以自己写：

```dockerfile
FROM python:3.12-slim

RUN apt-get update && apt-get install -y ffmpeg nodejs npm && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN cd web && npm install && npm run build
RUN python -m server.setup_models

EXPOSE 8848
VOLUME ["/app/data"]
CMD ["python", "-m", "uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8848"]
```

构建运行：
```bash
docker build -t lingpu-free .
docker run -d -p 8848:8848 -v $(pwd)/data:/app/data --name lingpu lingpu-free
```

> 官方没有提供镜像，上面这个是模板，按需调整。
