"""全量抓取守护进程 —— 自动处理源站限流，直到 1858 首全部抓完。

源站限流规则（实测）：
    GUEST_QUOTA_EXCEEDED: 每小时最多 1000 次
    超限后需等待约 1 小时恢复

策略：
    1. 每抓一首检查进度文件
    2. 遇到 429 就等待（从错误消息里解析"约 N 分钟后可以再试"）
    3. 等待后自动继续，直到全部完成
    4. 断线/重启都不丢进度

用法（后台常驻）：
    python -m server.fetch_daemon
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server import db, fetch_all
from server.config import DATA_DIR

LIST_CACHE = DATA_DIR / ".library_list.json"
PROGRESS_FILE = DATA_DIR / ".library_done.json"
DAEMON_LOG = DATA_DIR / ".fetch_daemon.log"


def log(msg: str):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        with DAEMON_LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def parse_wait_seconds(text: str) -> int:
    """从 '约 19 分钟后可以再试' 解析等待秒数"""
    m = re.search(r"约\s*(\d+)\s*分钟", text)
    if m:
        return int(m.group(1)) * 60 + 30
    m = re.search(r"约\s*(\d+)\s*秒", text)
    if m:
        return int(m.group(1)) + 5
    return 600


def load_json(p: Path, default):
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            pass
    return default


def main():
    db.init_db()

    items = load_json(LIST_CACHE, [])
    if not items:
        log("没有清单缓存，先枚举…")
        sess = fetch_all.new_session()
        items = fetch_all.enumerate_all(sess)
        LIST_CACHE.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")

    log(f"清单: {len(items)} 首")

    round_no = 0
    while True:
        round_no += 1
        done = set(load_json(PROGRESS_FILE, {"done": []}).get("done") or [])
        todo = [x for x in items if x.get("id") not in done]

        if not todo:
            log(f"✅ 全部完成！共 {len(done)} 首")
            return 0

        log(f"第 {round_no} 轮：待抓 {len(todo)} 首，已完成 {len(done)} 首")

        ok_this_round = 0
        quota_hit = False

        for idx, item in enumerate(todo, 1):
            try:
                st, info = fetch_all.import_one(item)
            except Exception as e:
                log(f"  异常 {item.get('name', '?')[:24]}: {e}")
                time.sleep(3)
                continue

            if st == "ok":
                done.add(item["id"])
                ok_this_round += 1
                fetch_all.save_progress(done)
                if idx % 10 == 0:
                    log(f"  [{idx}/{len(todo)}] 本轮已抓 {ok_this_round}，累计 {len(done)}")
            elif st == "no_notes":
                done.add(item["id"])
                fetch_all.save_progress(done)
            else:
                reason = (info or {}).get("reason", "")
                if "detail_failed" in reason:
                    # 可能是限流，探测一下
                    sess = fetch_all.new_session()
                    try:
                        r = sess.get(f"{fetch_all.BASE}/api/v1/p/{item['id']}/detail", timeout=30)
                        if r.status_code == 429:
                            try:
                                msg = r.json().get("error", {}).get("message", "")
                            except ValueError:
                                msg = ""
                            wait = parse_wait_seconds(msg)
                            log(f"  ⏸ 触发限流：{msg or '429'}")
                            log(f"  ⏳ 等待 {wait//60} 分 {wait%60} 秒后继续…")
                            quota_hit = True
                            time.sleep(wait)
                            break
                    except Exception:
                        pass
                    time.sleep(2)

            time.sleep(fetch_all.MIN_GAP)

        if quota_hit:
            log("  限流等待结束，重新开始本轮")
            continue

        if ok_this_round == 0 and todo:
            log("本轮无进展，等待 3 分钟后重试")
            time.sleep(180)
            continue

        log(f"本轮结束：新增 {ok_this_round} 首，累计 {len(done)}/{len(items)}")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log("收到中断，进度已保存")
        sys.exit(0)
