"""检查 upload-audio 相关路由到底由哪个模块提供（排查桩函数覆盖真实实现）"""
import sys

sys.path.insert(0, ".")
from server import bridge, extra_apis

print(f"bridge 总路由: {len(bridge.app.routes)}")
print(f"extra_apis 路由: {len(extra_apis.router.routes)}")
print()

print("=== upload-audio 路由归属 ===")
for r in bridge.app.routes:
    p = getattr(r, "path", "")
    if "upload-audio" not in p:
        continue
    ep = getattr(r, "endpoint", None)
    mod = getattr(ep, "__module__", "?")
    name = getattr(ep, "__name__", "?")
    methods = ",".join(sorted(getattr(r, "methods", set()) or set()))
    mark = "⚠桩" if mod.endswith("extra_apis") else "✓真"
    print(f"  {mark} {methods:18s} {p:48s} {mod}.{name}")