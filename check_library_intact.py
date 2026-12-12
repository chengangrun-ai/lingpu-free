"""确认曲库数据完好"""
import sys

sys.path.insert(0, ".")
from server import db

with db.connect() as con:
    total = con.execute("SELECT COUNT(*) AS c FROM projects").fetchone()["c"]
    public = con.execute(
        "SELECT COUNT(*) AS c FROM projects WHERE visibility='public'"
    ).fetchone()["c"]
    private = con.execute(
        "SELECT COUNT(*) AS c FROM projects WHERE visibility='private' OR visibility IS NULL"
    ).fetchone()["c"]
    withtracks = con.execute(
        "SELECT COUNT(*) AS c FROM projects WHERE track_count > 0"
    ).fetchone()["c"]

print(f"工程总数:   {total}")
print(f"  公开曲库: {public}")
print(f"  私有工程: {private}")
print(f"  有轨道:   {withtracks}")

# 抽 3 首验证内容
rows = con.execute(
    "SELECT name, track_count FROM projects WHERE visibility='public' LIMIT 3"
).fetchall()
print("\n曲库抽样:")
for r in rows:
    print(f"  {r['name'][:40]:42s} {r['track_count']} 轨")