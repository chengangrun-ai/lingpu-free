"""
曲库抓取器 —— 通过 lingpu.cn **公开** API 拉取曲谱广场作品。

说明（重要）：
  · 这不是"攻击"或"入侵"。用的是网站对任何访客开放的公开接口：
      GET /api/v1/discover         → 公开作品列表（无需登录）
      GET /api/v1/p/{id}/detail    → 公开作品详情（无需登录）
  · 只抓取标记为 public 的作品，和浏览器里点开曲谱广场看到的一样。
  · 抓下来的作品仅用于个人本地研究/学习，请在本地使用。
  · 抓取有速率限制（默认 1.5 秒/首），不做高并发，避免给对方服务器压力。

用法：
    python -m server.fetch_library              # 抓前 200 首到本地曲库
    python -m server.fetch_library --limit 50   # 只抓 50 首
    python -m server.fetch_library --pages 10   # 抓 10 页
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server import db, music as music_mod

BASE = "https://lingpu.cn"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36"
PPQ = 480

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": UA,
    "Accept": "application/json",
    "Referer": BASE + "/square",
})


def fetch_discover(limit: int = 30, cursor: str | None = None) -> dict:
    params = {"limit": limit, "sort": "hot"}
    if cursor:
        params["cursor"] = cursor
    r = SESSION.get(f"{BASE}/api/v1/discover", params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def fetch_detail(pid: str) -> dict | None:
    try:
        r = SESSION.get(f"{BASE}/api/v1/p/{pid}/detail", timeout=30)
        if r.status_code != 200:
            return None
        return r.json()
    except requests.RequestException:
        return None


def convert_to_local(detail: dict) -> dict:
    """把原版工程详情转成本地格式（复用我们的 compat 层思路，但反方向）"""
    tracks_out = []
    raw_tracks = detail.get("tracks") or []
    for i, tr in enumerate(raw_tracks):
        nj = tr.get("notesJson") or "[]"
        try:
            notes_raw = json.loads(nj) if isinstance(nj, str) else nj
        except (ValueError, TypeError):
            notes_raw = []

        notes = []
        for n in notes_raw:
            if not isinstance(n, dict):
                continue
            if "startTick" in n:
                s = float(n["startTick"]) / PPQ
                d = max(0.0625, float(n.get("durationTicks", PPQ)) / PPQ)
            else:
                s = float(n.get("start", 0))
                d = float(n.get("dur", 1))
            notes.append({
                "pitch": int(n.get("pitch", 60)),
                "start": round(s, 6),
                "dur": round(d, 6),
                "vel": int(n.get("velocity", n.get("vel", 96))),
            })

        if not notes:
            continue

        tracks_out.append({
            "id": f"t{i}",
            "name": tr.get("instrument") or f"轨道{i+1}",
            "instrument": 0,
            "channel": i % 16,
            "muted": False,
            "solo": False,
            "volume": 100,
            "pan": 0,
            "notes": sorted(notes, key=lambda x: (x["start"], x["pitch"])),
        })

    # 和弦
    chords = []
    if detail.get("chordEvents"):
        for ce in detail["chordEvents"]:
            s = float(ce.get("startTick", 0)) / PPQ
            e = float(ce.get("endTick", PPQ)) / PPQ
            chords.append({
                "start": round(s, 6),
                "dur": round(max(0.25, e - s), 6),
                "symbol": str(ce.get("label", "C"))[:16],
            })

    bpm = float(detail.get("bpm", 120)) or 120.0
    return music_mod.normalize_project({
        "bpm": max(30.0, min(300.0, bpm)),
        "timeSignature": detail.get("timeSignature") or "4/4",
        "keySignature": "C",
        "tracks": tracks_out,
        "chords": chords,
    })


def import_one(item: dict, dry_run: bool = False) -> dict | None:
    pid = item.get("id")
    name = item.get("name") or "未命名"
    if not pid:
        return None

    detail = fetch_detail(pid)
    if not detail:
        return {"id": pid, "name": name, "status": "detail_failed"}

    try:
        data = convert_to_local(detail)
    except Exception as e:
        return {"id": pid, "name": name, "status": f"convert_failed: {e}"}

    note_count = sum(len(t["notes"]) for t in data["tracks"])
    if note_count == 0:
        return {"id": pid, "name": name, "status": "no_notes"}

    if dry_run:
        return {"id": pid, "name": name, "status": "dry_ok",
                "tracks": len(data["tracks"]), "notes": note_count}

    # 存到本地曲库（用公共用户 id=1 或者"本地用户"）
    with db.connect() as con:
        row = con.execute("SELECT id FROM users WHERE username='__local__'").fetchone()
        if row:
            uid = row["id"]
        else:
            con.execute(
                "INSERT INTO users(username,password,display,created_at) VALUES(?,?,?,?)",
                ("__local__", "local", "本地用户", db.now()),
            )
            uid = con.execute("SELECT id FROM users WHERE username='__local__'").fetchone()["id"]

        new_id = f"lp{uuid.uuid4().hex[:22]}"
        ts = db.now()
        con.execute(
            "INSERT OR REPLACE INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,"
            "data,source,visibility,license,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (new_id, uid, name[:120],
             f"来自曲谱广场 · 原作者 {item.get('creatorName','未知')}",
             data["bpm"], data["timeSignature"], data["keySignature"],
             db.jdump(data), "imported", "public",
             f"原站用户上传 · {item.get('creatorName', '未知')}",
             ts, ts),
        )

    return {"id": pid, "name": name, "status": "ok",
            "tracks": len(data["tracks"]), "notes": note_count}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=200, help="最多抓多少首")
    ap.add_argument("--page-size", type=int, default=30)
    ap.add_argument("--delay", type=float, default=1.5, help="每首间隔秒数")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    print(f"目标：{args.limit} 首，间隔 {args.delay}s")
    print("提示：这是网站公开接口，不是攻击。慢速抓取，避免给对方压力。\n")

    total = 0
    ok = 0
    failed = 0
    cursor = None
    seen = set()

    while total < args.limit:
        try:
            page = fetch_discover(min(args.page_size, args.limit - total), cursor)
        except Exception as e:
            print(f"列表请求失败: {e}")
            break

        items = page.get("items") or []
        if not items:
            break

        for item in items:
            if total >= args.limit:
                break
            iid = item.get("id")
            if iid in seen:
                continue
            seen.add(iid)
            total += 1

            res = import_one(item, dry_run=args.dry_run)
            if res and res.get("status") in ("ok", "dry_ok"):
                ok += 1
                print(f"[{total}/{args.limit}] OK  {res['name'][:34]:34s} "
                      f"{res['tracks']}轨 {res['notes']}音符")
            elif res:
                failed += 1
                print(f"[{total}/{args.limit}] --  {res['name'][:34]:34s} {res['status']}")
            time.sleep(args.delay)

        cursor = page.get("nextCursor") or page.get("cursor")
        if not cursor:
            print("\n没有更多页了")
            break

    print(f"\n完成：成功 {ok}，跳过/失败 {failed}，共处理 {total}")


if __name__ == "__main__":
    main()
