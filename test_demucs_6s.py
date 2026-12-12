"""用官方 htdemucs_6s 模型分离同一首对比歌曲，并记录各 stem 身份/大小。"""
from __future__ import annotations
import subprocess, sys, time
from pathlib import Path

src = Path(r"tests\_tmp\compare_song.mp3")
out = Path(r"tests\_tmp\demucs_6s_real")
out.mkdir(parents=True, exist_ok=True)
cmd = [sys.executable, "-m", "demucs", "-n", "htdemucs_6s", "-o", str(out), str(src)]
print("cmd:", " ".join(cmd), flush=True)
t0 = time.time()
r = subprocess.run(cmd, text=True, capture_output=True, timeout=2400)
print("elapsed_sec:", round(time.time()-t0, 1), "returncode:", r.returncode)
if r.stdout:
    print("stdout_tail:\n", r.stdout[-1800:])
if r.stderr:
    print("stderr_tail:\n", r.stderr[-1800:])
files = sorted(out.rglob("*.wav"))
print("stems_found:", len(files))
for f in files:
    print(f.stem, f.stat().st_size, str(f))
sys.exit(r.returncode)
