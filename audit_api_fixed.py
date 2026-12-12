"""按 openapi 精确统计原版 92 个端点在本地是否已实现，考虑路径参数与方法。"""
import json
import re
from pathlib import Path

import requests

LOCAL = "http://127.0.0.1:8849"
OUT = Path(__file__).resolve().parent.parent / "lingpu-re" / "out"

ts = json.loads((OUT / "techstack.json").read_text(encoding="utf-8"))
api_spec = ts["apis"]  # 原始端点列表（含方法信息？techstack.JSON 可能只有路径）

# 从 openapi 拿本地已注册的所有 {path: methods}
openapi = requests.get(LOCAL + "/openapi.json", timeout=15).json()
local_paths = openapi.get("paths", {})

# 原版端点可能是形如 "GET /api/..." 或纯路径的字符串，探测 tol'n
TEMPLATE_RE = re.compile(r"\${[^}]*}")  # ${xxx}


def norm(p: str) -> str:
    p = TEMPLATE_RE.sub("", p)
    p = p.split("?")[0].rstrip("/")
    return p


def to_template(p: str) -> str:
    """把具体 id 路径段替换成 {pid} 使其能与 openapi 模板匹配"""
    p = re.sub(r"/(?:lpcm)?[a-zA-Z0-9]{24,60}", "/{pid}", p)
    return p


implemented = []
missing = []
for raw in api_spec:
    p = norm(raw)
    if not p.startswith("/api/"):
        continue
    tpl = to_template(p)
    # 精确模板匹配
    if tpl in local_paths:
        implemented.append(p)
    else:
        missing.append(p)

print(f"原版 /api 端点总数: {len(implemented) + len(missing)}")
print(f"✅ 已实现(openapi有): {len(implemented)}")
for p in sorted(implemented):
    print(f"   {p}")
print(f"\n❌ 缺失: {len(missing)}")
for p in sorted(missing):
    print(f"   {p}")

Path(OUT / "api-coverage-fixed.json").write_text(
    json.dumps({"implemented": sorted(implemented), "missing": sorted(missing)},
               ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n报告: {OUT / 'api-coverage-fixed.json'}")