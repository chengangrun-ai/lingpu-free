import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server import db

db.init_db()
with db.connect() as con:
    cols = [r[1] for r in con.execute("PRAGMA table_info(projects)")]
    print("projects 表字段:", cols)

    total = con.execute("SELECT COUNT(*) AS c FROM projects").fetchone()["c"]
    imported = con.execute(
        "SELECT COUNT(*) AS c FROM projects WHERE source='imported'"
    ).fetchone()["c"]
    public = con.execute(
        "SELECT COUNT(*) AS c FROM projects WHERE visibility='public'"
    ).fetchone()["c"]
    print(f"\n工程总数: {total}")
    print(f"导入曲库: {imported}")
    print(f"公开作品: {public}")

    print("\n前几首:")
    for r in con.execute(
        "SELECT name, bpm, source, visibility FROM projects ORDER BY updated_at DESC LIMIT 10"
    ):
        print(f"  {r['name'][:44]:46s} bpm={r['bpm']:<6} {r['source']:<10} {r['visibility']}")
