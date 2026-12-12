"""完整上传链路测试：模拟前端点击上传 → 分轨转录 → 出多轨工程"""
import io
import sys
import time
from pathlib import Path

import requests

B = "http://127.0.0.1:8849"
SONG = Path(r"tests\_tmp\compare_song.mp3")

print("=" * 60)
print("本地上传链路实测（对齐原站完整转录）")
print("=" * 60)

raw = SONG.read_bytes()
print(f"歌曲: {SONG.name}  {len(raw)/1024/1024:.1f} MB")

# 1. init
r = requests.post(f"{B}/api/v1/upload-audio/init",
                  json={"filename": SONG.name, "size": len(raw)}, timeout=30)
if r.status_code != 200:
    print("init 失败:", r.text[:200]); sys.exit(1)
uid = r.json()["uploadId"]
print(f"[1] init OK  uid={uid[:12]}…")

# 2. 分块上传
chunk_size = 4 * 1024 * 1024
n_chunks = (len(raw) + chunk_size - 1) // chunk_size
for i in range(n_chunks):
    blob = raw[i * chunk_size:(i + 1) * chunk_size]
    r = requests.post(f"{B}/api/v1/upload-audio/{uid}/chunk/{i}",
                      files={"chunk": ("blob", blob, "application/octet-stream")}, timeout=120)
    print(f"[2] chunk {i+1}/{n_chunks}  HTTP {r.status_code}")

# 3. complete（真转录，分轨要几分钟）
print("[3] complete（分轨转录中，需要几分钟…）")
t0 = time.time()
r = requests.post(f"{B}/api/v1/upload-audio/{uid}/complete", timeout=1800)
elapsed = time.time() - t0
print(f"    HTTP {r.status_code}  耗时 {elapsed:.0f}s")
if r.status_code != 200:
    print("    ", r.text[:400]); sys.exit(1)

j = r.json()
print(f"    projectId = {j.get('projectId')}")
print(f"    音符      = {j.get('notes')}")
print(f"    轨道数    = {j.get('tracks')}")
print(f"    模式      = {j.get('mode')}")

# 4. 读回工程，对比原站
pid = j["projectId"]
r = requests.get(f"{B}/api/v1/projects/{pid}", timeout=60)
p = r.json()
print(f"\n[4] 读回工程")
print(f"    BPM   = {p.get('bpm')}          （原站 75）")
print(f"    拍号  = {p.get('timeSignature')}")
print(f"    调号  = {(p.get('key') or {}).get('tonic')}  （原站 ♭A=G#）")
tracks = p.get("tracks") or []
print(f"    轨道  = {len(tracks)} 条          （原站 4 条）")
for t in tracks:
    nj = t.get("notesJson")
    try:
        import json
        cnt = len(json.loads(nj)) if nj else 0
    except Exception:
        cnt = 0
    print(f"      · {t.get('instrument') or t.get('name'):12s} {cnt:5d} 音符")

print("\n" + "=" * 60)
print("对比结论")
print("=" * 60)
print(f"  BPM:     原站 75     本地 {p.get('bpm')}")
print(f"  轨道数:  原站 4      本地 {len(tracks)}")
print(f"  调号:    原站 ♭A     本地 {(p.get('key') or {}).get('tonic')}")