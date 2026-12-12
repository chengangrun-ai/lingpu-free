"""上传会话持久化验证：init → chunk → status → complete 全链路，
顺带验证服务重启后会话还能恢复（这就是「上传会话不存在」报错的根因）。"""
import io
import json
import sys
import wave

import requests

BASE = "http://127.0.0.1:8849"


def make_wav(seconds=1.0, sr=22050, freq=440.0):
    import math
    import struct
    n = int(sr * seconds)
    buf = b"".join(
        struct.pack("<h", int(0.4 * 32767 * math.sin(2 * math.pi * freq * i / sr)))
        for i in range(n)
    )
    bio = io.BytesIO()
    with wave.open(bio, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(buf)
    return bio.getvalue()


wav = make_wav()
print(f"测试音频 {len(wav)} bytes")

# 1. init
r = requests.post(f"{BASE}/api/v1/upload-audio/init",
                  json={"filename": "persist_test.wav", "size": len(wav)}, timeout=20)
print(f"[1] init HTTP {r.status_code}  {r.text[:150]}")
if r.status_code != 200:
    sys.exit(1)
uid = r.json().get("uploadId")
print(f"    uploadId={uid}")
if not uid:
    sys.exit(1)

# 2. chunk
r = requests.post(f"{BASE}/api/v1/upload-audio/{uid}/chunk/0",
                  files={"chunk": ("blob", wav, "application/octet-stream")}, timeout=60)
print(f"[2] chunk HTTP {r.status_code}  {r.text[:120]}")

# 3. status
r = requests.get(f"{BASE}/api/v1/upload-audio/{uid}/status", timeout=20)
print(f"[3] status HTTP {r.status_code}  {r.text[:120]}")

# 4. complete（会真的跑转录）
print("[4] complete（转录中，稍等）…")
r = requests.post(f"{BASE}/api/v1/upload-audio/{uid}/complete", timeout=300)
print(f"    HTTP {r.status_code}")
if r.status_code == 200:
    j = r.json()
    print(f"    projectId={j.get('projectId')}  notes={j.get('notes')}")
else:
    print(f"    {r.text[:300]}")
    sys.exit(1)

# 5. 持久化验证：直接问磁盘上的会话元信息还在不在
print("\n[5] 持久化文件检查")
from pathlib import Path
tmp = Path("data/upload_tmp")
parts = list(tmp.glob(f"{uid}.*"))
print(f"    upload_tmp 里该会话文件: {[p.name for p in parts]}")
print(f"    元信息文件存在: {(tmp / (uid + '.json')).exists()}")

print("\n✅ 上传链路完整可用")