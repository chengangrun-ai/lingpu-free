"""
曲库全量抓取器 —— 从 lingpu.cn 公开 API 拉取全部 1858 首。

特性：
  · 断点续传：已抓过的 id 记录在 data/.library_done.json，重跑自动跳过
  · 并发抓取：默认 4 线程（对公开接口，礼貌但不龟速）
  · 失败重试：每首最多重试 3 次，退避 1/2/4 秒
  · 实时进度：每 20 首报一次
  · 断线续跑：Ctrl+C 中断后重跑会接着抓

用法：
    python -m server.fetch_all                 # 全量 1858 首
    python -m server.fetch_all --workers 6     # 6 线程
    python -m server.fetch_all --dry-run       # 只列清单不下载
    python -m server.fetch_all --resume        # 跳过已完成的（默认行为）
    python -m server.fetch_all --reset         # 清空进度重新抓

说明：全程只用网站对任何访客开放的公开接口，不做任何攻击/越权行为。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server import db, music as music_mod
from server.config import DATA_DIR

BASE = "https://lingpu.cn"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36")
PPQ = 480
PAGE_SIZE = 50
PROGRESS_FILE = DATA_DIR / ".library_done.json"

_lock = threading.Lock()
_stats = {"ok": 0, "skip": 0, "fail": 0, "no_notes": 0}
_RATE_HITS = 0
# 全局节流：每抓一首之间的最小间隔（秒）。源站限流时自动调大。
_pace_lock = threading.Lock()
_last_fetch_at = 0.0
MIN_GAP = float(os.environ.get("LP_FETCH_GAP", "0.8"))


def _throttle():
    """全局节流：保证任意两次详情请求之间至少间隔 MIN_GAP 秒"""
    global _last_fetch_at
    with _pace_lock:
        now = time.time()
        wait = MIN_GAP - (now - _last_fetch_at)
        if wait > 0:
            time.sleep(wait)
        _last_fetch_at = time.time()


def new_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Accept": "application/json",
        "Referer": BASE + "/square",
        "Accept-Language": "zh-CN,zh;q=0.9",
    })
    return s


def load_progress() -> set[str]:
    if PROGRESS_FILE.exists():
        try:
            j = json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
            return set(j.get("done") or [])
        except (ValueError, OSError):
            return set()
    return set()


def save_progress(done: set[str]) -> None:
    tmp = PROGRESS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"done": sorted(done)}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(PROGRESS_FILE)


def fetch_page(sess: requests.Session, limit: int = PAGE_SIZE,
               cursor: str | None = None, sort: str = "hot") -> dict:
    params = {"limit": limit, "sort": sort}
    if cursor:
        params["cursor"] = cursor
    for attempt in range(4):
        try:
            r = sess.get(f"{BASE}/api/v1/discover", params=params, timeout=40)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(2 ** attempt)
                continue
            r.raise_for_status()
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("列表请求失败")


def enumerate_all(sess: requests.Session, want: int | None = None,
                  sorts: tuple[str, ...] = ("hot", "latest")) -> list[dict]:
    """枚举全部作品（合并 hot + latest 两个排序，去重）"""
    seen: dict[str, dict] = {}
    for sort in sorts:
        cursor = None
        page_no = 0
        while True:
            page_no += 1
            try:
                j = fetch_page(sess, PAGE_SIZE, cursor, sort)
            except Exception as e:
                print(f"  [sort={sort} page={page_no}] 失败: {e}")
                break
            items = j.get("items") or []
            total = j.get("total")
            for it in items:
                iid = it.get("id")
                if iid and iid not in seen:
                    seen[iid] = it
            got = len(seen)
            print(f"  [sort={sort}] 第 {page_no} 页 +{len(items)} → 累计 {got}"
                  + (f" / {total}" if total else ""))
            cursor = j.get("nextCursor")
            if not cursor or not items:
                break
            if want and got >= want:
                break
            time.sleep(0.25)
        if want and len(seen) >= want:
            break
    return list(seen.values())


def convert_to_local(detail: dict) -> dict:
    """原版工程详情 → 本地格式"""
    tracks_out = []
    for i, tr in enumerate(detail.get("tracks") or []):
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
            "muted": False, "solo": False, "volume": 100, "pan": 0,
            "notes": sorted(notes, key=lambda x: (x["start"], x["pitch"])),
        })

    chords = []
    for ce in (detail.get("chordEvents") or []):
        s = float(ce.get("startTick", 0)) / PPQ
        e = float(ce.get("endTick", PPQ)) / PPQ
        chords.append({"start": round(s, 6), "dur": round(max(0.25, e - s), 6),
                       "symbol": str(ce.get("label", "C"))[:16]})

    bpm = float(detail.get("bpm", 120)) or 120.0
    return music_mod.normalize_project({
        "bpm": max(30.0, min(300.0, bpm)),
        "timeSignature": detail.get("timeSignature") or "4/4",
        "keySignature": "C",
        "tracks": tracks_out,
        "chords": chords,
    })


def fetch_detail(sess: requests.Session, pid: str) -> dict | None:
    """抓详情。源站有 429 限流，必须自适应退避。"""
    global _RATE_HITS
    for attempt in range(5):
        try:
            r = sess.get(f"{BASE}/api/v1/p/{pid}/detail", timeout=40)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return None
            if r.status_code == 429:
                # 被限流：指数退避，并全局降速
                with _lock:
                    _RATE_HITS += 1
                wait = min(60, 3 * (2 ** attempt))
                time.sleep(wait)
                continue
            if r.status_code in (500, 502, 503, 504):
                time.sleep(2 * (attempt + 1))
                continue
            return None
        except requests.RequestException:
            if attempt == 4:
                return None
            time.sleep(2 * (attempt + 1))
    return None


def local_uid() -> int:
    with db.connect() as con:
        row = con.execute("SELECT id FROM users WHERE username='__local__'").fetchone()
        if row:
            return row["id"]
        con.execute("INSERT INTO users(username,password,display,created_at) VALUES(?,?,?,?)",
                    ("__local__", "local", "本地用户", db.now()))
        return con.execute("SELECT id FROM users WHERE username='__local__'").fetchone()["id"]


_UID_CACHE: int | None = None


def get_uid() -> int:
    global _UID_CACHE
    if _UID_CACHE is None:
        _UID_CACHE = local_uid()
    return _UID_CACHE


def import_one(item: dict, retry_sess=True) -> tuple[str, dict]:
    """抓一首并入库。返回 (status, info)"""
    global MIN_GAP
    pid = item.get("id")
    name = (item.get("name") or "未命名")[:120]
    if not pid:
        return "fail", {"name": name}

    _throttle()
    before = _RATE_HITS
    sess = new_session()
    detail = fetch_detail(sess, pid)
    # 被限流过就自动放慢
    if _RATE_HITS > before:
        with _lock:
            MIN_GAP = min(3.0, MIN_GAP * 1.5)

    if not detail:
        return "fail", {"name": name, "reason": "detail_failed"}

    try:
        data = convert_to_local(detail)
    except Exception as e:
        return "fail", {"name": name, "reason": f"convert: {e}"}

    note_count = sum(len(t["notes"]) for t in data["tracks"])
    if note_count == 0:
        return "no_notes", {"name": name}

    uid = get_uid()
    new_id = f"lp{pid}"
    ts = db.now()
    creator = item.get("creatorName") or "未知"
    inst_names = "、".join(t["name"] for t in data["tracks"] if t.get("name"))[:500]
    with db.connect() as con:
        con.execute(
            "INSERT OR REPLACE INTO projects(id,user_id,name,description,bpm,time_sig,"
            "key_sig,data,source,visibility,license,track_count,instruments,"
            "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (new_id, uid, name, f"来自曲谱广场 · 原作者 {creator}",
             data["bpm"], data["timeSignature"], data["keySignature"],
             db.jdump(data), "imported", "public",
             f"原站用户上传 · 原作者 {creator}",
             len(data["tracks"]), inst_names, ts, ts),
        )
    return "ok", {"name": name, "tracks": len(data["tracks"]), "notes": note_count}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0, help="0 = 全量")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--gap", type=float, default=0.0, help="两次请求最小间隔秒数")
    args = ap.parse_args()

    global MIN_GAP
    if args.gap > 0:
        MIN_GAP = args.gap

    db.init_db()
    if args.reset and PROGRESS_FILE.exists():
        PROGRESS_FILE.unlink()
        print("已清空抓取进度")

    done = load_progress()
    print(f"已抓过: {len(done)} 首（间隔 {MIN_GAP}s）")

    sess = new_session()
    LIST_CACHE = DATA_DIR / ".library_list.json"
    if LIST_CACHE.exists() and not args.reset:
        try:
            items = json.loads(LIST_CACHE.read_text(encoding="utf-8"))
            print(f"\n复用清单缓存：{len(items)} 首（删 {LIST_CACHE.name} 可重新枚举）")
        except (ValueError, OSError):
            items = []
    else:
        items = []

    if not items:
        print("\n正在枚举全部作品清单（hot + latest 两个排序合并）…")
        items = enumerate_all(sess, want=args.limit or None)
        try:
            LIST_CACHE.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
            print(f"清单已缓存到 {LIST_CACHE.name}")
        except OSError:
            pass
    print(f"\n枚举完成：共 {len(items)} 首唯一作品")

    todo = [it for it in items if it.get("id") not in done]
    print(f"待抓: {len(todo)} 首（跳过已完成 {len(items) - len(todo)} 首）")

    if args.dry_run:
        for i, it in enumerate(todo[:20], 1):
            print(f"  {i}. {it.get('name')} ({it.get('trackCount')} 轨)")
        print(f"  … 共 {len(todo)} 首")
        return

    if not todo:
        print("没有需要抓的，全部已完成")
        return

    print(f"\n开始抓取（{args.workers} 线程）…\n")
    t0 = time.time()
    counter = {"n": 0}

    def work(item):
        st, info = import_one(item)
        with _lock:
            counter["n"] += 1
            n = counter["n"]
            _stats[st] = _stats.get(st, 0) + 1
            if st == "ok":
                done.add(item["id"])
            if n % 20 == 0 or n == len(todo):
                el = time.time() - t0
                rate = n / el if el > 0 else 0
                eta = (len(todo) - n) / rate if rate > 0 else 0
                print(f"[{n}/{len(todo)}] ok={_stats['ok']} skip={_stats['skip']} "
                      f"nonotes={_stats['no_notes']} fail={_stats['fail']} "
                      f"| {rate:.1f}首/s ETA {eta/60:.1f}min")
                save_progress(done)
        return st, info

    try:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futures = [ex.submit(work, it) for it in todo]
            for f in as_completed(futures):
                f.result()
    except KeyboardInterrupt:
        print("\n\n中断，保存进度…")

    save_progress(done)
    el = time.time() - t0
    print(f"\n{'='*60}")
    print(f"完成：耗时 {el/60:.1f} 分钟")
    print(f"  成功入库: {_stats['ok']}")
    print(f"  无音符:   {_stats['no_notes']}")
    print(f"  失败:     {_stats['fail']}")
    print(f"  进度已存: {len(done)} 首")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
