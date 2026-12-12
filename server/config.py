"""Lingpu-Free 后端配置。所有路径、密钥、限额集中在这里。"""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
PROJECT_DIR = DATA_DIR / "projects"
EXPORT_DIR = DATA_DIR / "exports"
DB_PATH = DATA_DIR / "lingpu.db"

for d in (DATA_DIR, UPLOAD_DIR, PROJECT_DIR, EXPORT_DIR):
    d.mkdir(parents=True, exist_ok=True)

# --- 安全 ---
# 首次启动自动生成并持久化，避免每次重启 token 失效
_SECRET_FILE = DATA_DIR / ".secret_key"
if _SECRET_FILE.exists():
    SECRET_KEY = _SECRET_FILE.read_text(encoding="utf-8").strip()
else:
    SECRET_KEY = secrets.token_urlsafe(48)
    _SECRET_FILE.write_text(SECRET_KEY, encoding="utf-8")

ALGORITHM = "HS256"
TOKEN_EXPIRE_DAYS = 30

# --- 上传限制（自由配置，默认全放开）---
MAX_AUDIO_MB = int(os.environ.get("LP_MAX_AUDIO_MB", "200"))
MAX_IMAGE_MB = int(os.environ.get("LP_MAX_IMAGE_MB", "40"))
MAX_MIDI_MB = int(os.environ.get("LP_MAX_MIDI_MB", "20"))
MAX_PDF_MB = int(os.environ.get("LP_MAX_PDF_MB", "60"))

ALLOWED_AUDIO = {".mp3", ".wav", ".flac", ".m4a", ".ogg"}
ALLOWED_IMAGE = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
ALLOWED_MIDI = {".mid", ".midi"}
ALLOWED_SCORE = {".pdf"} | ALLOWED_IMAGE

# --- 计算限额（本地免费，这里只做防滥用保护，不收费）---
# 单次识别最长页数，防止一次传 500 页把机器拖死
MAX_OMR_PAGES = int(os.environ.get("LP_MAX_OMR_PAGES", "30"))
# 单次音频转录最长秒数
MAX_TRANSCRIBE_SECONDS = int(os.environ.get("LP_MAX_TRANSCRIBE_SECONDS", "600"))

# --- 服务 ---
HOST = os.environ.get("LP_HOST", "127.0.0.1")
PORT = int(os.environ.get("LP_PORT", "8848"))

APP_NAME = "灵谱自由版 Lingpu-Free"
APP_VERSION = "1.0.0"
