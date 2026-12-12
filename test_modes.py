"""测试原站三种转录模式：full / stems / practice"""
import sys
import time
from pathlib import Path

import requests

B = "http://127.0.0.1:8849"
SONG = Path(r"tests\_tmp\compare_song.mp3")


def upload_and_transcribe(opts: dict, label: str):
    raw = SONG.read_bytes()
    print(f"\n{'='*60}")
    print(f"测试模式: {label}   options={opts}")
    print("=" * 60)

    r = requests.post(f"{B}/api/v1/upload-audio/init",
                      json={"filename": SONG.name, "size": len(raw)}, timeout=30)
    if r.status_code != 200:
        print("  init 失败:", r.text[:150]); return None
    uid = r.json()["uploadId"]

    cs = 4 * 1024 * 1024
    for i in range((len(raw) + cs - 1) // cs):
        requests.post(f"{B}/api/v1/upload-audio/{uid}/chunk/{i}",
                      files={"chunk": ("b", raw[i*cs:(i+1)*cs], "application/octet-stream")},
                      timeout=120)

    t0 = time.time()
    r = requests.post(f"{B}/api/v1/upload-audio/{uid}/complete",
                      json=opts, timeout=3600)
    el = time.time() - t0
    print(f"  HTTP {r.status_code}  耗时 {el:.0f}s")
    if r.status_code != 200:
        print("  ", r.text[:300]); return None
    j = r.json()
    print(f"  projectId = {j.get('projectId')}")
    print(f"  mode      = {j.get('mode')}")
    print(f"  notes     = {j.get('notes')}")
    print(f"  tracks    = {j.get('tracks')}")
    if j.get("instrument"):
        print(f"  instrument= {j['instrument']}")
    if j.get("stems"):
        print(f"  分轨文件   = {[s['name'] for s in j['stems']]}")
        pid = j["projectId"]
        for s in j["stems"]:
            rr = requests.get(B + s["url"], timeout=60)
            print(f"    {s['name']:6s} HTTP {rr.status_code}  {len(rr.content)/1024/1024:.1f} MB")
    return j


which = sys.argv[1] if len(sys.argv) > 1 else "stems"

if which == "stems":
    upload_and_transcribe({"mode": "stems"}, "只分轨")
elif which == "practice":
    upload_and_transcribe({"mode": "practice", "instrument": "vocal"}, "练习包-人声")
elif which == "full":
    upload_and_transcribe({"mode": "full", "style": "band", "harmony": "piano"}, "完整转录")
elif which == "all":
    upload_and_transcribe({"mode": "stems"}, "只分轨")
    upload_and_transcribe({"mode": "practice", "instrument": "vocal"}, "练习包-人声")
    upload_and_transcribe({"mode": "full", "style": "band", "harmony": "piano"}, "完整转录")
