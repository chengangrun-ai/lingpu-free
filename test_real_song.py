"""真实歌曲转录验证：上传一首歌 → 识别轨道/音符/BPM。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, ".")
from server import engines

AUDIO = Path("data/uploads/87dd5433cc7b41cfa4b94906254a1a15.mp3")
print(f"输入: {AUDIO.name}  {AUDIO.stat().st_size/1024/1024:.1f} MB")

t0 = time.time()
r = engines.transcribe_audio(str(AUDIO))
elapsed = time.time() - t0

p = r["project"]
tr = [len(t["notes"]) for t in p["tracks"]]
print(f"耗时 {elapsed:.0f}s")
print(f"轨道数 {len(p['tracks'])}")
print(f"每轨音符 {tr[:10]}")
print(f"BPM {p['bpm']}  拍号 {p['timeSignature']}")
print(f"总音符 {r['notes']}")
print("乐器:", [t.get("name") for t in p["tracks"]][:10])