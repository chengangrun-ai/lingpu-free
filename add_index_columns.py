"""给 projects 表加索引列，让曲谱广场不用解析完整 JSON 也能拿到轨道信息"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server import db, music as music_mod

db.init_db()

with db.connect() as con:
    cols = [r[1] for r in con.execute("PRAGMA table_info(projects)")]
    print("现有字段:", cols)

    if "track_count" not in cols:
        con.execute("ALTER TABLE projects ADD COLUMN track_count INTEGER NOT NULL DEFAULT 0")
        print("+ 添加 track_count")
    if "instruments" not in cols:
        con.execute("ALTER TABLE projects ADD COLUMN instruments TEXT NOT NULL DEFAULT ''")
        print("+ 添加 instruments")

# 回填已有数据
with db.connect() as con:
    rows = con.execute(
        "SELECT id, data, track_count FROM projects WHERE track_count=0"
    ).fetchall()
    print(f"\n需要回填: {len(rows)} 条")
    fixed = 0
    for r in rows:
        try:
            data = music_mod.normalize_project(db.jload(r["data"], {}))
        except Exception:
            continue
        tracks = data.get("tracks") or []
        names = "、".join(t["name"] for t in tracks if t.get("name"))
        con.execute(
            "UPDATE projects SET track_count=?, instruments=? WHERE id=?",
            (len(tracks), names[:500], r["id"]),
        )
        fixed += 1
    print(f"回填完成: {fixed} 条")

with db.connect() as con:
    con.execute("CREATE INDEX IF NOT EXISTS idx_projects_pub_updated "
                "ON projects(visibility, updated_at DESC)")
    n = con.execute("SELECT COUNT(*) AS c FROM projects").fetchone()["c"]
    pub = con.execute("SELECT COUNT(*) AS c FROM projects WHERE visibility='public'").fetchone()["c"]
    print(f"\n总计 {n} 个工程，公开 {pub} 个")
