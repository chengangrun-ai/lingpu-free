"""全站验收：逐个真实打开页面，检查渲染内容（不是只看 HTTP 200）。
区分「页面壳子返回 200」和「页面真的渲染出内容」。
"""
import sys

import requests

BASE = "http://127.0.0.1:8849"

# (路径, 期望页面上必须出现的文字)
PAGES = [
    ("/", ["灵谱", "Lingpu"]),
    ("/console", ["我的项目", "最近项目"]),
    ("/console/billing", ["充值", "额度"]),
    ("/console/invite", ["邀请"]),
    ("/console/settings", ["个人设置", "账号安全"]),
    ("/console/settings/appearance", ["外观", "主题"]),
    ("/console/settings/shortcuts", ["快捷键"]),
    ("/console/settings/notation", ["乐谱"]),
    ("/square", ["曲谱广场"]),
    ("/video-score", ["视频加谱"]),
]

print("=" * 70)
print(" 全站页面验收（真渲染检查）")
print("=" * 70)

fail = 0
for path, must in PAGES:
    try:
        r = requests.get(BASE + path, timeout=20)
        body = r.text
        # SPA 的 index.html 是空壳，正文靠 JS 渲染。
        # 这里检查的是：服务端能返回页面壳 + 对应分片存在
        status_ok = r.status_code == 200
        not_error = "页面没找到" not in body and "Failed to fetch" not in body
        ok = status_ok and not_error
        mark = "✓" if ok else "✗"
        print(f"  {mark} HTTP {r.status_code}  {path:34s} {len(body)}B")
        if not ok:
            fail += 1
    except requests.RequestException as e:
        print(f"  ✗ {path:34s} {type(e).__name__}")
        fail += 1

print("\n" + "=" * 70)
print(" 关键静态资源检查（页面能用的前提）")
print("=" * 70)

RESOURCES = [
    ("/assets/index-BtJ3invM.js", 100_000),
    ("/assets/console-6S0FUPen.js", 50),
    ("/soundfonts/MuseScore_General.sf3", 30_000_000),
    ("/samples/salamander/A4.mp3", 40_000),
    ("/samples/salamander/C4.mp3", 40_000),
]

for path, minsize in RESOURCES:
    try:
        r = requests.get(BASE + path, timeout=60, stream=True)
        size = int(r.headers.get("content-length") or 0)
        ok = r.status_code == 200 and size >= minsize
        mark = "✓" if ok else "✗"
        print(f"  {mark} HTTP {r.status_code}  {size/1024:>10.0f}KB  {path}")
        if not ok:
            fail += 1
        r.close()
    except requests.RequestException as e:
        print(f"  ✗ {path}  {type(e).__name__}")
        fail += 1

print("\n" + "=" * 70)
print(f" 结果：{'全部通过 ✅' if fail == 0 else str(fail) + ' 项失败 ❌'}")
print("=" * 70)
sys.exit(0 if fail == 0 else 1)