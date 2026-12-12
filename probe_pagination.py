"""探测 discover 接口的分页机制，确认能否全量拿到 1858 首"""
import json
import requests

BASE = "https://lingpu.cn"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36"
S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept": "application/json", "Referer": BASE + "/square"})


def probe(limit=30, cursor=None, sort="hot", **extra):
    p = {"limit": limit, "sort": sort}
    if cursor:
        p["cursor"] = cursor
    p.update(extra)
    r = S.get(f"{BASE}/api/v1/discover", params=p, timeout=40)
    return r


print("=" * 70)
print("1) 基础请求，看返回结构")
print("=" * 70)
r = probe(limit=5)
print("STATUS:", r.status_code)
try:
    j = r.json()
    print("返回顶层字段:", list(j.keys()))
    for k, v in j.items():
        if k == "items":
            print(f"  items: {len(v)} 条")
            if v:
                print("  第一条字段:", list(v[0].keys()))
        else:
            print(f"  {k}: {json.dumps(v, ensure_ascii=False)[:180]}")
except Exception as e:
    print("非 JSON:", r.text[:300])

print()
print("=" * 70)
print("2) 试不同 limit，看最大能取多少")
print("=" * 70)
for lim in (30, 50, 100, 200, 500):
    try:
        rr = probe(limit=lim)
        jj = rr.json()
        n = len(jj.get("items") or [])
        print(f"  limit={lim:4d} -> HTTP {rr.status_code}, 实际返回 {n} 条")
    except Exception as e:
        print(f"  limit={lim:4d} -> 错误 {e}")

print()
print("=" * 70)
print("3) 试分页参数（cursor / offset / page）")
print("=" * 70)
r1 = probe(limit=5)
j1 = r1.json()
cursor = j1.get("nextCursor") or j1.get("cursor") or j1.get("next")
print("第一页 nextCursor =", cursor)
ids1 = [i["id"] for i in (j1.get("items") or [])]
print("第一页 ids:", ids1)

if cursor:
    r2 = probe(limit=5, cursor=cursor)
    j2 = r2.json()
    ids2 = [i["id"] for i in (j2.get("items") or [])]
    print("第二页 ids:", ids2)
    print("是否有重叠:", bool(set(ids1) & set(ids2)))

# 试 offset
for param in ("offset", "page", "skip", "from"):
    try:
        rr = S.get(f"{BASE}/api/v1/discover", params={"limit": 5, "sort": "hot", param: 5}, timeout=30)
        jj = rr.json()
        ids = [i["id"] for i in (jj.get("items") or [])]
        same = ids == ids1
        print(f"  {param}=5 -> {ids[:2]}... 与第一页相同? {same}")
    except Exception as e:
        print(f"  {param}=5 -> {e}")

print()
print("=" * 70)
print("4) 试不同 sort 值")
print("=" * 70)
for s in ("hot", "latest", "new", "fork", "favorite", "play"):
    try:
        rr = S.get(f"{BASE}/api/v1/discover", params={"limit": 3, "sort": s}, timeout=30)
        jj = rr.json() if rr.status_code == 200 else {}
        ids = [i["id"] for i in (jj.get("items") or [])]
        print(f"  sort={s:10s} -> HTTP {rr.status_code}, {len(ids)} 条")
    except Exception as e:
        print(f"  sort={s:10s} -> {e}")

print()
print("=" * 70)
print("5) 页码总数线索（找 total / count 字段）")
print("=" * 70)
try:
    rr = S.get(f"{BASE}/api/v1/discover", params={"limit": 1, "sort": "hot"}, timeout=30)
    print("limit=1 返回:", json.dumps(rr.json(), ensure_ascii=False)[:400])
except Exception as e:
    print(e)
