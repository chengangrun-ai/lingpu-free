"""清理测试残留工程"""
import requests

B = "http://127.0.0.1:8849"
TEST_NAMES = ["persist_test", "验收测试工程", "测试项目A", "测试新建工程", "测试项目"]

r = requests.get(B + "/api/v1/projects?limit=300", timeout=30)
items = r.json().get("items", [])
print(f"当前工程 {len(items)} 个")

removed = 0
for p in items:
    name = p.get("name", "")
    if any(t in name for t in TEST_NAMES):
        pid = p.get("id")
        d = requests.delete(f"{B}/api/v1/projects/{pid}", timeout=20)
        if d.status_code == 200:
            removed += 1
            print(f"  删除 {name[:30]}  ({pid[:12]}…)")

print(f"\n清理 {removed} 个测试工程")
r2 = requests.get(B + "/api/v1/projects?limit=1", timeout=30)
print(f"剩余总数: {r2.json().get('total')}")