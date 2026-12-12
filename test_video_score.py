"""实测视频识谱完整链路：上传 → 轮询 → 渲染 → 下载"""
import json
import time
from pathlib import Path

import requests

BASE = "http://127.0.0.1:8849"
VIDEO = Path("tests/_tmp/test_video.mp4")

print("=" * 60)
print("视频识谱实测")
print("=" * 60)

# 0. 配置
r = requests.get(f"{BASE}/api/v1/video-score/config", timeout=20)
cfg = r.json()
print(f"\n[0] 配置: {cfg}")
assert cfg.get("enabled") is True, "视频识谱没开"

# 1. 上传
print(f"\n[1] 上传 {VIDEO.name} ({VIDEO.stat().st_size} bytes)")
t0 = time.time()
with VIDEO.open("rb") as f:
    r = requests.post(f"{BASE}/api/v1/video-score/jobs",
                      files={"file": (VIDEO.name, f, "video/mp4")}, timeout=300)
print(f"    HTTP {r.status_code}  耗时 {time.time()-t0:.2f}s")
if r.status_code != 200:
    print(f"    失败: {r.text[:400]}")
    raise SystemExit(1)
job = r.json()["job"]
jid = job["jobId"]
print(f"    jobId={jid}  stage={job['stage']}  progress={job['progressPercent']}%")

# 2. 轮询
print(f"\n[2] 轮询任务状态")
last_stage = None
for i in range(60):
    time.sleep(2)
    r = requests.get(f"{BASE}/api/v1/video-score/jobs/{jid}", timeout=30)
    j = r.json()["job"]
    if j["stage"] != last_stage:
        print(f"    {j['stage']:14s} {j['progressPercent']:3d}%"
              + (f"  error={j['error']}" if j.get("error") else ""))
        last_stage = j["stage"]
    if j["stage"] in ("transcribed", "completed", "failed"):
        break

print(f"\n[3] 最终状态: {j['stage']}  {j['progressPercent']}%")
if j.get("error"):
    print(f"    错误: {j['error']}")

# 4. 拿谱面
print(f"\n[4] 获取谱面数据")
r = requests.get(f"{BASE}/api/v1/video-score/jobs/{jid}/score", timeout=30)
if r.status_code == 200:
    s = r.json()
    xml = s.get("musicXml") or ""
    jp = s.get("jianpu") or {}
    print(f"    MusicXML: {len(xml)} 字符")
    print(f"    简谱音符: {len(jp.get('notes') or [])} 个")
    print(f"    工程ID: {s.get('projectId')}")
    print(f"    识别音符: {s.get('notes')}")
    if xml:
        Path("tests/_tmp/video_score.musicxml").write_text(xml, encoding="utf-8")
        print(f"    已存: tests/_tmp/video_score.musicxml")
else:
    print(f"    HTTP {r.status_code}: {r.text[:200]}")

# 5. 渲染
print(f"\n[5] 触发渲染")
r = requests.post(f"{BASE}/api/v1/video-score/jobs/{jid}/render",
                  json={"notation": "staff", "position": "bottom",
                        "layout": "landscape", "originTick": 0}, timeout=600)
if r.status_code == 200:
    jj = r.json()["job"]
    print(f"    stage={jj['stage']}  downloadUrl={jj.get('downloadUrl')}")
    # 6. 下载
    if jj.get("downloadUrl"):
        print(f"\n[6] 下载成品")
        r = requests.get(BASE + jj["downloadUrl"], timeout=300)
        if r.status_code == 200:
            out = Path("tests/_tmp/video_score_out.mp4")
            out.write_bytes(r.content)
            print(f"    已下载 {len(r.content)} bytes -> {out}")
        else:
            print(f"    HTTP {r.status_code}")
else:
    print(f"    HTTP {r.status_code}: {r.text[:200]}")

print("\n" + "=" * 60)
print("完成")
print("=" * 60)
