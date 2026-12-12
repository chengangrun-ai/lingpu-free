"""对比原版 92 个 API 端点，找出本地还没实现的"""
import json
import re
import sys
from pathlib import Path

import requests

OUT = Path(__file__).resolve().parent.parent / "lingpu-re" / "out"
LOCAL = "http://127.0.0.1:8849"

ts = json.loads((OUT / "techstack.json").read_text(encoding="utf-8"))
apis = ts["apis"]

# 过滤出真实可测的 GET 端点
def normalize(p: str) -> str:
    p = p.replace("${encodeURIComponent(", "").replace("${", "").replace("}", "")
    p = p.split("?")[0].rstrip("/")
    return p

# 用占位 id 替换路径参数
PLACEHOLDER_ID = "lpcmul9gtgz00j56kilmpuekjca"

print(f"原版共 {len(apis)} 个 API 端点\n")

missing = []
ok_list = []
skipped = []

for raw in apis:
    p = normalize(raw)
    if not p.startswith("/api/"):
        continue
    # 跳过明显不是 GET 的（上传、登录等）
    if any(k in p for k in ("upload", "sign-in", "sign-out", "oauth", "webhook",
                            "topup", "convert", "redeem", "delete", "prune")):
        skipped.append(p)
        continue

    # 替换路径参数
    test_p = re.sub(r"/(cm[a-z0-9]+|lpcm[a-z0-9]+|[a-f0-9]{32})(/|$)",
                    f"/{PLACEHOLDER_ID}\\2", p)
    if "{" in test_p or "$" in test_p:
        skipped.append(p)
        continue

    try:
        r = requests.get(LOCAL + test_p, timeout=8)
        if r.status_code in (200, 204, 206):
            ok_list.append((p, r.status_code))
        elif r.status_code == 404:
            missing.append((p, r.status_code))
        else:
            ok_list.append((p, r.status_code))  # 400/403 也算接口存在
    except Exception as e:
        skipped.append(f"{p} ({type(e).__name__})")

print(f"✅ 已实现: {len(ok_list)}")
for p, c in ok_list:
    print(f"   {c}  {p}")

print(f"\n❌ 返回 404（缺接口）: {len(missing)}")
for p, c in missing:
    print(f"   {c}  {p}")

print(f"\n⏭ 跳过（非 GET / 需参数）: {len(skipped)}")
for p in skipped[:20]:
    print(f"   {p}")

# 输出待补清单
todo = [p for p, _ in missing]
Path(OUT / "missing-apis.json").write_text(
    json.dumps(todo, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n待补清单已写: {OUT / 'missing-apis.json'}")
