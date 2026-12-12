"""逐步骤调试抓取流程，定位卡在哪"""
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))

BASE = "https://lingpu.cn"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36")

S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept": "application/json",
                  "Referer": BASE + "/square"})

print("步骤 1: 读缓存清单")
t = time.time()
lst = json.loads(Path("data/.library_list.json").read_text(encoding="utf-8"))
print(f"  读到 {len(lst)} 首，耗时 {time.time()-t:.2f}s")

print("\n步骤 2: 读进度")
done = json.loads(Path("data/.library_done.json").read_text(encoding="utf-8"))["done"]
print(f"  已完成 {len(done)} 首")

todo = [x for x in lst if x.get("id") not in set(done)]
print(f"  待抓 {len(todo)} 首")
print(f"  第一个待抓: {todo[0].get('name')} id={todo[0].get('id')}")

print("\n步骤 3: 抓这一首的详情")
pid = todo[0]["id"]
t = time.time()
try:
    r = S.get(f"{BASE}/api/v1/p/{pid}/detail", timeout=45)
    el = time.time() - t
    print(f"  HTTP {r.status_code}  耗时 {el:.2f}s  大小 {len(r.content)}")
    if r.status_code == 200:
        d = r.json()
        print(f"  工程名: {d.get('name')}")
        print(f"  轨道数: {len(d.get('tracks') or [])}")
        tr = (d.get("tracks") or [{}])[0]
        nj = tr.get("notesJson") or "[]"
        print(f"  notesJson 长度: {len(nj)}")
        notes = json.loads(nj)
        print(f"  音符数: {len(notes)}")
    else:
        print(f"  响应: {r.text[:300]}")
except Exception as e:
    print(f"  异常: {type(e).__name__}: {e}")

print("\n步骤 4: 转换 + 入库")
try:
    from server import db, music as music_mod, fetch_all
    data = fetch_all.convert_to_local(d)
    print(f"  转换后轨道: {len(data['tracks'])}")
    n = sum(len(t["notes"]) for t in data["tracks"])
    print(f"  转换后音符: {n}")
    print("  开始入库…")
    t = time.time()
    st, info = fetch_all.import_one(todo[0])
    print(f"  结果: {st} {info}  耗时 {time.time()-t:.2f}s")
except Exception as e:
    import traceback
    print(f"  异常: {type(e).__name__}: {e}")
    traceback.print_exc()
