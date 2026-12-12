"""
原版前端 + 本地后端 桥接服务

思路：把 lingpu.cn 的原始前端（index.html + 全部 assets 分片）原封不动地跑起来，
      所有 /api/v1/* 请求由本服务接管，用本地 SQLite + 本地引擎实现。

这样：
  - 前端 100% 是原版（UI、编辑器、乐谱渲染、练琴模式，一行没改）
  - 后端是本地免费实现（不依赖 lingpu.cn 服务器、不花钱）
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import time
import uuid

import asyncio
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server import db, music as music_mod, engines, ai_music, compat
from server.config import BASE_DIR, DATA_DIR

ORIG_DIR = BASE_DIR.parent / "lingpu-original"
UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Lingpu Original Frontend + Local Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup():
    db.init_db()


# ============================================================ 本地会话（原版用 cookie）
SESSION_COOKIE = "lp_session"
_sessions: dict[str, int] = {}   # token -> user_id

# ★ 免登录模式：设 LP_AUTO_LOGIN=0 可关掉
AUTO_LOGIN = os.environ.get("LP_AUTO_LOGIN", "1") != "0"
AUTO_USERNAME = "__local__"
AUTO_DISPLAY = "本地用户"


def _ensure_auto_user() -> dict:
    """确保默认本地用户存在，返回该行"""
    with db.connect() as con:
        row = con.execute("SELECT * FROM users WHERE username=?", (AUTO_USERNAME,)).fetchone()
        if not row:
            con.execute(
                "INSERT INTO users(username,password,display,created_at) VALUES(?,?,?,?)",
                (AUTO_USERNAME, "local", AUTO_DISPLAY, db.now()),
            )
            row = con.execute("SELECT * FROM users WHERE username=?", (AUTO_USERNAME,)).fetchone()
        return db.row_to_dict(row)


def _get_user(request: Request) -> dict | None:
    # 免登录：永远返回本地用户，前端看到的就是"已登录"
    if AUTO_LOGIN:
        return _ensure_auto_user()

    tok = request.cookies.get(SESSION_COOKIE) or request.headers.get("Authorization", "").replace("Bearer ", "")
    if not tok:
        return None
    uid = _sessions.get(tok)
    if not uid:
        return None
    with db.connect() as con:
        row = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return db.row_to_dict(row)


def _require_user(request: Request) -> dict:
    u = _get_user(request)
    if not u:
        return None
    return u


def _err(code: int, message: str, error_code: str = "ERROR") -> JSONResponse:
    """原版错误格式：{error:{code,message}}"""
    return JSONResponse(
        status_code=code,
        content={"error": {"code": error_code, "message": message}},
    )


def _ok(data: Any) -> JSONResponse:
    return JSONResponse(content=data)


def _is_audio_track(track: dict) -> bool:
    """True for tracks that carry audio instead of notes (·分轨 / 人声·原声)."""
    rd = track.get("richDataJson")
    if not rd:
        return False
    try:
        meta = json.loads(rd) if isinstance(rd, str) else dict(rd)
    except (ValueError, TypeError):
        return False
    return meta.get("kind") in ("audio-track", "vocal-original")


# ============================================================ 认证（Better Auth 兼容）
@app.get("/api/auth/get-session")
def get_session(request: Request):
    u = _get_user(request)
    if not u:
        return _ok({"session": None, "user": None})
    return _ok({
        "session": {
            "expiresAt": "2027-12-01T00:00:00.000Z",
            "token": request.cookies.get(SESSION_COOKIE, ""),
            "createdAt": "2026-01-01T00:00:00.000Z",
            "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "userId": str(u["id"]),
        },
        "user": {
            "id": str(u["id"]),
            "name": u["display"] or u["username"],
            "email": f"{u['username']}@local.lingpu-free",
            "emailVerified": True,
            "phoneNumber": "138****0000" if u["username"] == AUTO_USERNAME else u["username"],
            "phoneNumberVerified": True,
            "createdAt": "2026-01-01T00:00:00.000Z",
            "updatedAt": "2026-01-01T00:00:00.000Z",
        },
    })


@app.post("/api/auth/sign-in/username")
async def sign_in_username(request: Request):
    body = await request.json()
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    with db.connect() as con:
        row = con.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if not row:
        # 自动注册（本地单机，方便）
        import hashlib
        salt = uuid.uuid4().hex
        pw = hashlib.sha256((salt + password).encode()).hexdigest()
        with db.connect() as con:
            cur = con.execute(
                "INSERT INTO users(username,password,display,created_at) VALUES(?,?,?,?)",
                (username, f"{salt}${pw}", username, db.now()),
            )
            uid = cur.lastrowid
    else:
        uid = row["id"]

    tok = uuid.uuid4().hex
    _sessions[tok] = uid
    resp = _ok({"ok": True, "token": tok})
    resp.set_cookie(SESSION_COOKIE, tok, max_age=86400 * 365, httponly=False, samesite="lax")
    return resp


@app.post("/api/auth/sign-in/phone")
async def sign_in_phone(request: Request):
    body = await request.json()
    phone = (body.get("phoneNumber") or "").strip()
    if not phone:
        return _err(400, "请输入手机号")
    with db.connect() as con:
        row = con.execute("SELECT * FROM users WHERE username=?", (phone,)).fetchone()
        if not row:
            cur = con.execute(
                "INSERT INTO users(username,password,display,created_at) VALUES(?,?,?,?)",
                (phone, "local", phone, db.now()),
            )
            uid = cur.lastrowid
        else:
            uid = row["id"]
    tok = uuid.uuid4().hex
    _sessions[tok] = uid
    resp = _ok({"ok": True, "token": tok})
    resp.set_cookie(SESSION_COOKIE, tok, max_age=86400 * 365, httponly=False, samesite="lax")
    return resp


@app.post("/api/auth/sign-out")
def sign_out(request: Request):
    tok = request.cookies.get(SESSION_COOKIE)
    if tok and tok in _sessions:
        del _sessions[tok]
    resp = _ok({"ok": True})
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@app.post("/api/v1/auth/phone/send-otp")
def send_otp(body: dict | None = None):
    return _ok({"ok": True, "code": "000000", "message": "本地环境：任意验证码都能过"})


@app.post("/api/v1/auth/phone/sign-in")
async def phone_sign_in(request: Request):
    return await sign_in_phone(request)


# ============================================================ 额度（本地无限）
@app.get("/api/v1/quota")
def get_quota(request: Request):
    return _ok({"transcribeQuotaSeconds": 99999999})


@app.get("/api/v1/wallet")
def get_wallet(request: Request):
    return _ok({"SPARK": "99999", "SPARK_EARNED": "0", "SECONDS": "99999999", "FORK_CREDIT": "9999"})


@app.get("/api/v1/wallet/ledger")
def get_ledger(request: Request):
    return _ok({"items": [], "nextCursor": None})


@app.get("/api/v1/pay/availability")
def pay_availability(request: Request):
    return _ok({"exhaustedPackageIds": []})


@app.get("/api/v1/pay/packages")
def pay_packages(request: Request):
    return _ok({"packages": []})


@app.get("/api/v1/staff/me")
def staff_me(request: Request):
    return _ok({"userId": "0", "isRoot": False, "roles": [], "permissions": [], "available": True})


@app.get("/api/v1/redeem-admin/me")
def redeem_me(request: Request):
    return _ok({"operator": False})


# ============================================================ 站点信息
@app.get("/api/v1/site/announcement")
def announcement(request: Request):
    return _ok({"announcement": {
        "title": "本地版运行中",
        "body": "你现在跑的是原版前端 + 本地后端。所有数据都存在这台电脑上。",
        "level": "info",
        "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
    }})


@app.get("/api/v1/site/whats-new")
def whats_new(request: Request):
    return _ok({"whatsNew": None})


@app.get("/api/v1/onboarding")
def onboarding(request: Request):
    return _ok({"status": "done"})


# ============================================================ 工程
def _row_to_api_project(row: dict) -> dict:
    """把数据库行转成**原版真实格式**（tracks[].notesJson + notesPerTrack）"""
    data = music_mod.normalize_project(db.jload(row["data"], {}))
    meta = {
        "id": row["id"],
        "name": row["name"],
        "description": row.get("description") or "",
        "source": row.get("source") or "uploaded",
        "visibility": row.get("visibility") or "private",
        "content_revision": 1,
        "created_at_iso": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(row["created_at"])),
        "updated_at_iso": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(row["updated_at"])),
    }
    return compat.local_to_original(data, meta)


@app.get("/api/v1/projects")
def list_projects(request: Request, limit: int = 200, offset: int = 0):
    """工程列表。

    关键：列表接口**不能返回完整音符数据**（1000+ 工程会让序列化爆掉）。
    这里返回轻量元信息，前端打开具体工程时再调 /api/v1/projects/{id} 拿全量。
    """
    u = _get_user(request)
    if not u:
        return _ok({"items": []})
    limit = max(1, min(limit, 500))
    with db.connect() as con:
        rows = con.execute(
            "SELECT id,name,description,bpm,time_sig,key_sig,source,visibility,"
            "track_count,created_at,updated_at FROM projects WHERE user_id=? "
            "ORDER BY updated_at DESC LIMIT ? OFFSET ?",
            (u["id"], limit, max(0, offset)),
        ).fetchall()

    items = []
    for r in rows:
        d = dict(r)
        items.append({
            "id": d["id"],
            "name": d["name"],
            "description": d["description"] or None,
            "bpm": int(round(d["bpm"] or 120)),
            "timeSignature": d["time_sig"] or "4/4",
            "chords": [],
            "instruments": [],
            "modelVersion": "local-1.0",
            "contentRevision": 1,
            "trackCount": int(d.get("track_count") or 0),
            "createdAt": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(d["created_at"])),
            "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(d["updated_at"])),
            "originType": d["source"] or "uploaded",
            "visibility": d["visibility"] or "private",
            "publishedAt": None,
            "takenDown": False,
            "tracks": [],
            "readOnly": False,
            "allTrackTokensJson": None,
            "tempoMap": [{"tick": 0, "bpm": float(d["bpm"] or 120)}],
            "chordEvents": [],
            "key": {"tonic": 0, "mode": "major", "fifths": 0},
        })
    return _ok({"items": items, "total": len(items)})


@app.get("/api/v1/projects/{pid}")
def get_project(pid: str, request: Request):
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    return _ok(_row_to_api_project(dict(row)))


# ---------------------------------------------------------------- 转录任务 + SSE
# 原站前端（index-BtJ3invM.js）要求：
#   completion 响应必须有 {taskId, streamUrl}
#   streamUrl 必须是 /api/v1/stream/<taskId>?projectId=<pid>
#   EventSource 监听 transcribe_progress / transcribe_partial /
#   transcribe_notes / transcribe_complete / error
#   GET /api/v1/tasks/<taskId>/snapshot 用于断线恢复
#   completion 带 X-Lingpu-Project-Id 时，结果必须写进该工程
import queue as _queue
import threading as _threading

_TASKS: dict[str, dict] = {}
_TASK_LOCK = _threading.Lock()


def _chords_from_stems(stem_paths: dict, bpm: float, fifths: int | None) -> list[dict]:
    """Recognise chords from the harmonic stems mixed together.

    Measured on the 断桥残雪 ground truth (88 chord groups):

        chord-only stem   97.7% exact
        melody-only stem   0.0% exact   (a single line cannot define a chord)
        full mix          40.9% exact

    So the input matters more than the algorithm: chords must be read from the
    instruments that actually play harmony (piano/guitar/other), not from the mix.
    """
    import tempfile

    import numpy as np
    import soundfile as sf

    from server import chords_audio

    harmonic = [stem_paths[k] for k in ("piano", "guitar", "other") if k in stem_paths]
    if not harmonic:
        return []
    try:
        acc = None
        sr = None
        for p in harmonic:
            y, s = sf.read(str(p), always_2d=False, dtype="float32")
            y = np.asarray(y, dtype=np.float32)
            if y.ndim > 1:
                y = y.mean(axis=1)
            if sr is None:
                sr = s
            elif s != sr:
                continue
            acc = y if acc is None else (acc[: min(len(acc), len(y))] + y[: min(len(acc), len(y))])
        if acc is None or sr is None:
            return []
        peak = float(np.max(np.abs(acc))) or 1.0
        if peak > 1.0:
            acc = acc / peak
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as fh:
            tmp = fh.name
        sf.write(tmp, acc, sr)
        import os
        try:
            res = chords_audio.recognize(tmp, fifths=fifths)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        events = chords_audio.to_tick_events(res["chords"], ppq=480, bpm=bpm)
        print(f"[chords] audio recognition: {len(res['chords'])} segs -> "
              f"{len(events)} events", flush=True)
        return events
    except Exception as exc:  # noqa: BLE001
        print(f"[chords] audio recognition skipped: {exc}", flush=True)
        return []


def _estimate_chord_events(proj: dict, stem_paths: dict | None = None) -> list[dict]:
    """和弦事件：优先从音频分轨识别，拿不到音频才退回音符反推。

    音频路线实测远优于音符反推（和弦轨 97.7% vs 音符反推 62.1%），因为音符是
    有损摘要，且无法表达声部排列。只有在没有分轨音频时才用 chords2 兜底。
    """
    key_sig = str(proj.get("keySignature") or "C")
    bpm = float(proj.get("bpm") or 120)
    fifths = None
    try:
        from server import chords as _ch
        import re as _re
        flat_keys = {"F": -1, "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5, "Gb": -6}
        sharp_keys = {"G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6}
        fifths = flat_keys.get(key_sig) or sharp_keys.get(key_sig) or 0
    except Exception:  # noqa: BLE001
        fifths = 0

    if stem_paths:
        events = _chords_from_stems(stem_paths, bpm, fifths)
        if events:
            return events

    try:
        from server import chords2

        notes: list[dict] = []
        harmonic = {"钢琴", "吉他", "其他", "贝斯", "弦乐"}
        for tr in proj.get("tracks") or []:
            if _is_audio_track(tr):
                continue
            if str(tr.get("name") or "") not in harmonic:
                continue
            for n in tr.get("notes") or []:
                notes.append({"pitch": int(n["pitch"]),
                              "start": float(n.get("start", 0)),
                              "dur": float(n.get("dur", 0.25))})
        if len(notes) < 40:
            return []
        events = chords2.estimate_chords(notes, key_sig, smooth=0.2, min_score=0.3)
        # 前端只接受长度 1-16 的标签、startTick 升序不重叠
        out = []
        for e in events:
            label = str(e.get("label") or "")[:16]
            if not label:
                continue
            out.append({"startTick": int(e["startTick"]),
                        "endTick": int(e["endTick"]), "label": label})
        return out
    except Exception as exc:  # noqa: BLE001
        print(f"[chords] estimate skipped: {exc}", flush=True)
        return []


def _task_new(task_id: str, project_id: str, mode: str) -> dict:
    state = {
        "taskId": task_id,
        "projectId": project_id,
        "mode": mode,
        "status": "running",
        "queue": _queue.Queue(),
        "events": [],
        "snapshot": None,
        "finished": _threading.Event(),
    }
    with _TASK_LOCK:
        _TASKS[task_id] = state
    return state


def _task_emit(state: dict, event: str, data: dict) -> None:
    payload = {"event": event, "data": data}
    with _TASK_LOCK:
        state["events"].append(payload)
    state["queue"].put(payload)


def _task_finish(state: dict, event: str, data: dict) -> None:
    _task_emit(state, event, data)
    state["status"] = "done" if event != "error" else "failed"
    state["finished"].set()
    # 让还挂着的 EventSource 读到最后一条后退出
    state["queue"].put(None)


@app.get("/api/v1/tasks/{task_id}/snapshot")
def task_snapshot(task_id: str):
    with _TASK_LOCK:
        state = _TASKS.get(task_id)
        snap = dict(state["snapshot"]) if state and state.get("snapshot") else None
    if not snap:
        return _err(404, "任务不存在或尚无快照", "TASK_NOT_FOUND")
    return _ok(snap)


@app.get("/api/v1/stream/{task_id}")
async def task_stream(task_id: str, projectId: str | None = None):
    with _TASK_LOCK:
        state = _TASKS.get(task_id)
    if not state:
        return _err(404, "任务不存在", "TASK_NOT_FOUND")
    if projectId and projectId != state["projectId"]:
        return _err(400, "projectId 与任务不匹配", "PROJECT_MISMATCH")

    async def gen():
        # 先补发已完成的历史事件（页面对断线重连的容忍）
        idx = 0
        while True:
            with _TASK_LOCK:
                pending = state["events"][idx:]
            if pending:
                for ev in pending:
                    idx += 1
                    yield (f"event: {ev['event']}\n"
                           f"data: {json.dumps(ev['data'], ensure_ascii=False)}\n\n")
                continue
            if state["finished"].is_set():
                break
            await asyncio.sleep(0.2)
        yield ": done\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    })


@app.post("/api/v1/projects/{pid}/export-midi")
async def export_midi(pid: str, request: Request):
    """Export the stored project as a Standard MIDI File.

    Matches the original client: POST, binary body, extension .mid, and the
    current project revision returned as x-project-content-revision.
    """
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    data = db.jload(row["data"], {})
    body = {}
    try:
        raw = await request.body()
        if raw:
            body = json.loads(raw) or {}
    except (ValueError, TypeError):
        body = {}
    # An export request may carry the current unsaved editor state.
    if isinstance(body, dict) and body.get("tracks"):
        try:
            data = compat.original_to_local(body)
        except Exception as exc:
            print(f"[export] body snapshot rejected: {exc}", flush=True)
    try:
        raw_midi = music_mod.project_to_midi(data)
    except Exception as exc:
        return _err(500, f"MIDI 导出失败: {exc}", "EXPORT_FAILED")
    name = (row["name"] or "project").replace('"', "")[:60]
    # HTTP headers are latin-1 only: keep an ASCII fallback name and carry the
    # real (possibly Chinese) name in the RFC 5987 filename* parameter.
    ascii_name = "".join(c for c in name if ord(c) < 128).strip() or "project"
    return Response(
        content=raw_midi,
        media_type="audio/midi",
        headers={
            "Content-Disposition":
                f"attachment; filename=\"{ascii_name}.mid\"; "
                f"filename*=UTF-8''{quote(name + '.mid')}",
            "x-project-content-revision": str(int(row["content_revision"] or 0))
            if "content_revision" in row.keys() else "0",
        },
    )


@app.post("/api/v1/projects/{pid}/export-bundle")
async def export_bundle(pid: str, request: Request):
    """Export a zip containing the MIDI score plus any produced stem audio.

    Ready-made stems are added only when they were actually generated for this
    project; the archive never fabricates audio that does not exist.
    """
    import io
    import zipfile

    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    data = db.jload(row["data"], {})
    body = {}
    try:
        raw = await request.body()
        if raw:
            body = json.loads(raw) or {}
    except (ValueError, TypeError):
        body = {}
    if isinstance(body, dict) and body.get("tracks"):
        try:
            data = compat.original_to_local(body)
        except Exception as exc:
            print(f"[export] body snapshot rejected: {exc}", flush=True)

    want_parts = set()
    q = request.query_params.get("parts") or ""
    if q:
        want_parts = {p.strip() for p in q.split(",") if p.strip()}

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        try:
            zf.writestr(f"{row['name'] or 'project'}.mid",
                        music_mod.project_to_midi(data))
        except Exception as exc:
            return _err(500, f"MIDI 打包失败: {exc}", "EXPORT_FAILED")

        stem_dir = DATA_DIR / "stems" / pid
        if stem_dir.is_dir() and (not want_parts or "stems" in want_parts):
            names = {"vocals": "人声", "drums": "鼓", "bass": "贝斯",
                     "guitar": "吉他", "piano": "钢琴", "other": "其他"}
            for src in ("vocals", "drums", "bass", "guitar", "piano", "other"):
                p = stem_dir / f"{src}.wav"
                if p.is_file() and p.stat().st_size > 1000:
                    zf.write(p, f"{names[src]}·分轨.wav")

        zf.writestr("project.json", db.jdump(data))

        # 打包里也放一份曲谱：MusicXML 与 PDF，用的就是 export-score-pdf 同一套引擎。
        if not want_parts or "score" in want_parts:
            from server import score_export as _se
            base_title = (row["name"] or "project")[:60]
            try:
                _xml = _se.project_to_musicxml(data, title=base_title)
                zf.writestr(f"{base_title}.musicxml", _xml)
            except Exception as exc:  # noqa: BLE001
                print(f"[bundle] musicxml skipped: {exc}", flush=True)
            try:
                _pdf_path = DATA_DIR / f".bundle_{pid}.pdf"
                _se.render_score_pdf(_xml, _pdf_path, title=base_title,
                                     bpm=float(data.get("bpm") or 120),
                                     key_name=str(data.get("keySignature") or ""))
                zf.write(_pdf_path, f"{base_title}.pdf")
            except Exception as exc:  # noqa: BLE001
                print(f"[bundle] pdf skipped: {exc}", flush=True)
            finally:
                try:
                    _pdf_path.unlink(missing_ok=True)
                except (OSError, UnboundLocalError):
                    pass

    name = (row["name"] or "project").replace('"', "")[:60]
    ascii_name = "".join(c for c in name if ord(c) < 128).strip() or "project"
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition":
                f"attachment; filename=\"{ascii_name}.zip\"; "
                f"filename*=UTF-8''{quote(name + '.zip')}",
            "x-project-content-revision": str(int(row["content_revision"] or 0))
            if "content_revision" in row.keys() else "0",
        },
    )


@app.post("/api/v1/projects")
async def create_project(request: Request):
    u = _get_user(request)
    if not u:
        return _err(401, "请先登录", "UNAUTHORIZED")
    body = await request.json() if await request.body() else {}
    name = (body.get("name") or "未命名工程")[:120]
    data = music_mod.new_project_data()
    pid = uuid.uuid4().hex
    ts = db.now()
    with db.connect() as con:
        con.execute(
            "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,data,"
            "source,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, u["id"], name, "", 120, "4/4", "C", db.jdump(data),
             body.get("originType", "manual"), "private", ts, ts),
        )
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    return _ok(_row_to_api_project(dict(row)))


@app.put("/api/v1/projects/{pid}/snapshot")
@app.post("/api/v1/projects/{pid}/snapshot")
async def save_snapshot(pid: str, request: Request):
    u = _get_user(request)
    if not u:
        return _err(401, "请先登录", "UNAUTHORIZED")
    body = await request.json()
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not row:
            return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
        # 用 compat 层把原版格式转回本地格式
        data = compat.original_to_local(body)
        con.execute(
            "UPDATE projects SET data=?,bpm=?,time_sig=?,key_sig=?,updated_at=? WHERE id=?",
            (db.jdump(data), data["bpm"], data["timeSignature"], data["keySignature"], db.now(), pid),
        )
    rev = int(body.get("contentRevision") or 0) + 1
    return _ok({"ok": True, "contentRevision": rev, "success": "已保存"})


@app.patch("/api/v1/projects/{pid}/tracks")
async def patch_tracks(pid: str, request: Request):
    """增量保存（原版会调）"""
    return await save_snapshot(pid, request)


@app.delete("/api/v1/projects/{pid}")
def delete_project(pid: str, request: Request):
    u = _get_user(request)
    if not u:
        return _err(401, "请先登录", "UNAUTHORIZED")
    with db.connect() as con:
        con.execute("DELETE FROM projects WHERE id=? AND user_id=?", (pid, u["id"]))
    return _ok({"ok": True})


@app.post("/api/v1/projects/{pid}/fork")
def fork_project(pid: str, request: Request):
    u = _get_user(request)
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not row:
            return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
        new_id = uuid.uuid4().hex
        ts = db.now()
        con.execute(
            "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,data,"
            "source,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (new_id, u["id"] if u else 1, row["name"] + "（副本）", row["description"],
             row["bpm"], row["time_sig"], row["key_sig"], row["data"],
             row["source"], "private", ts, ts),
        )
    return _ok({"projectId": new_id, "paid": False, "priceSpark": None})


# ============================================================ 曲谱广场
@app.get("/api/v1/discover")
def discover(request: Request, limit: int = 30, cursor: str | None = None,
             sort: str = "hot", q: str | None = None):
    """曲谱广场（原版契约：{items, nextCursor, total}）

    性能要点：1000+ 作品时不能每首都解析完整工程 JSON。
    这里只读轻量表字段；instrument 列表从 license/description 里拿不到，
    所以额外存一份精简索引表（见 ensure_library_index）。
    """
    limit = max(1, min(int(limit or 30), 100))
    off = int(cursor) if cursor and str(cursor).isdigit() else 0

    where = ["visibility='public'"]
    args: list = []
    if q:
        where.append("(name LIKE ? OR description LIKE ?)")
        args += [f"%{q}%", f"%{q}%"]
    wsql = " AND ".join(where)

    order = "updated_at DESC"
    if sort == "latest":
        order = "created_at DESC"

    with db.connect() as con:
        total = con.execute(
            f"SELECT COUNT(*) AS c FROM projects WHERE {wsql}", args
        ).fetchone()["c"]
        rows = con.execute(
            f"SELECT id,name,description,bpm,time_sig,license,updated_at,"
            f"track_count,instruments "
            f"FROM projects WHERE {wsql} ORDER BY {order} LIMIT ? OFFSET ?",
            args + [limit, off],
        ).fetchall()

    items = []
    for r in rows:
        d = dict(r)
        lic = d.get("license") or ""
        creator = "本地用户"
        if "原作者" in lic:
            creator = lic.split("原作者")[-1].strip() or creator
        # 乐器名去重（同一轨多个 region 会重复同一乐器）
        seen_inst = []
        for x in (d.get("instruments") or "").split("、"):
            x = x.strip()
            if x and x not in seen_inst:
                seen_inst.append(x)
        items.append({
            "id": d["id"],
            "name": d["name"],
            "creatorName": creator,
            "description": d["description"] or None,
            "bpm": int(round(d["bpm"] or 120)),
            "timeSignature": d["time_sig"] or "4/4",
            "instruments": seen_inst,
            "trackCount": int(d.get("track_count") or len(seen_inst) or 1),
            "playCount": 0,
            "forkCount": 0,
            "favoriteCount": 0,
            "forkPriceSpark": None,
            "publishedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(d["updated_at"])),
        })

    nxt = str(off + limit) if off + limit < total else None
    return _ok({"items": items, "nextCursor": nxt, "total": total})


@app.get("/api/v1/p/{pid}/detail")
def public_detail(pid: str, request: Request):
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    return _ok(_row_to_api_project(dict(row)))


@app.get("/api/v1/favorites")
def favorites(request: Request):
    return _ok({"items": []})


@app.post("/api/v1/favorites/{pid}")
def toggle_fav(pid: str, request: Request):
    return _ok({"favorited": True})


@app.get("/api/v1/user/messages")
def messages(request: Request):
    return _ok({"rows": [], "total": 0, "unreadCount": 0})


@app.get("/api/v1/user/me/preferences")
def user_preferences(request: Request):
    """用户偏好设置"""
    return _ok({
        "theme": "light",
        "language": "zh-CN",
        "editorFontSize": 14,
        "editorZoom": 1,
        "autoSave": True,
        "playbackVolume": 0.8,
        "metronomeEnabled": False,
        "showNoteNames": False,
        "keyColors": {"L": "#8b7cf6", "R": "#22b8e0", "velocityShade": True},
    })


@app.put("/api/v1/user/me/preferences")
@app.patch("/api/v1/user/me/preferences")
async def save_user_preferences(request: Request):
    return _ok({"ok": True})


@app.get("/api/v1/feedback/mine")
def feedback_mine(request: Request, page: int = 1, pageSize: int = 10):
    """我的意见反馈（本地版没有历史记录）"""
    return _ok({"rows": [], "total": 0, "page": page, "pageSize": pageSize})


@app.post("/api/v1/feedback")
async def submit_feedback(request: Request):
    return _ok({"ok": True, "id": "local-feedback"})


@app.get("/api/v1/projects/{pid}/publication")
def project_publication(pid: str, request: Request):
    """工程发布状态"""
    with db.connect() as con:
        row = con.execute(
            "SELECT visibility, name, description FROM projects WHERE id=?", (pid,)
        ).fetchone()
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    d = dict(row)
    vis = d["visibility"] or "private"
    return _ok({
        "id": pid,
        "name": d["name"],
        "description": d["description"] or None,
        "visibility": vis,
        "publishedAt": None if vis == "private" else "2026-01-01T00:00:00.000Z",
        "takenDown": False,
        "genre": None,
    })


@app.put("/api/v1/projects/{pid}/publication")
@app.post("/api/v1/projects/{pid}/publication")
async def set_publication(pid: str, request: Request):
    """发布 / 下架"""
    body = await request.json()
    vis = body.get("visibility") or "private"
    if vis not in ("private", "unlisted", "public"):
        vis = "private"
    with db.connect() as con:
        con.execute("UPDATE projects SET visibility=?, updated_at=? WHERE id=?",
                    (vis, db.now(), pid))
    return _ok({"ok": True, "visibility": vis})


@app.get("/api/v1/projects/{pid}/render-audio")
def render_audio(pid: str, format: str = "mp3", bitrate: int = 320, warm: int = 0):
    """音频渲染 —— 本地用纯 Python 合成，不依赖外部服务。

    原版是服务端渲染 mp3 并缓存；本地版按需现场合成再转码。
    """
    import io
    import struct
    import wave

    with db.connect() as con:
        row = con.execute("SELECT data, name FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")

    data = music_mod.normalize_project(db.jload(row["data"], {}))
    bpm = float(data["bpm"] or 120)
    spb = 60.0 / bpm

    events = []
    for tr in data["tracks"]:
        for n in tr["notes"]:
            events.append((n["start"] * spb, n["dur"] * spb, n["pitch"], n.get("vel", 96)))
    if not events:
        return _err(400, "工程里没有音符", "EMPTY_PROJECT")

    end = max(s + d for s, d, _, _ in events) + 0.5
    sr = 22050
    total = int(end * sr)
    buf = [0.0] * total

    for start, dur, pitch, vel in events:
        i0 = int(start * sr)
        n_samp = max(1, int(dur * sr))
        freq = 440.0 * (2 ** ((pitch - 69) / 12))
        amp = (vel / 127.0) * 0.22
        for k in range(n_samp):
            idx = i0 + k
            if idx >= total:
                break
            env = min(1.0, k / (0.01 * sr)) * max(0.0, 1.0 - k / n_samp)
            buf[idx] += amp * env * (
                math.sin(2 * math.pi * freq * k / sr)
                + 0.25 * math.sin(4 * math.pi * freq * k / sr)
            )

    peak = max(1e-9, max(abs(x) for x in buf))
    scale = 0.9 / peak

    wav_io = io.BytesIO()
    with wave.open(wav_io, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = b"".join(
            struct.pack("<h", max(-32767, min(32767, int(x * scale * 32767))))
            for x in buf
        )
        wf.writeframes(frames)

    raw = wav_io.getvalue()
    name = (row["name"] or "project")[:40]
    safe = quote(name)

    if format == "mp3" and shutil.which("ffmpeg"):
        tmp_in = DATA_DIR / f".render_{pid}.wav"
        tmp_out = DATA_DIR / f".render_{pid}.mp3"
        try:
            tmp_in.write_bytes(raw)
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp_in),
                 "-b:a", f"{bitrate}k", str(tmp_out)],
                capture_output=True, timeout=300,
            )
            if tmp_out.exists() and tmp_out.stat().st_size > 1000:
                return Response(
                    content=tmp_out.read_bytes(),
                    media_type="audio/mpeg",
                    headers={"Content-Disposition":
                             f"attachment; filename=\"audio.mp3\"; "
                             f"filename*=UTF-8''{safe}.mp3"},
                )
        finally:
            for p in (tmp_in, tmp_out):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass

    return Response(
        content=raw,
        media_type="audio/wav",
        headers={"Content-Disposition":
                 f"attachment; filename=\"audio.wav\"; "
                 f"filename*=UTF-8''{safe}.wav"},
    )


@app.get("/api/v1/user/conversations")
def conversations(request: Request):
    return _ok({"rows": [], "unreadCount": 0})


@app.get("/api/v1/referral/my")
def referral_my(request: Request):
    return _ok({
        "code": "LOCAL0", "link": "http://127.0.0.1:8849/invite/LOCAL0",
        "inviterRewardSeconds": 180, "inviteeRewardSeconds": 300,
        "transcribeBonusSeconds": 300, "milestones": [],
        "invited": 0, "invitedNames": [],
    })


@app.get("/api/v1/feature-events")
def feature_events(request: Request):
    return _ok({"items": []})


@app.get("/api/v1/video-score/config")
def video_score_config():
    """视频识谱配置 —— 由 video_score 模块提供真实能力"""
    from server import video_score
    return video_score.get_config()


# 挂载视频识谱全部路由
from server import video_score as _video_score
app.include_router(_video_score.router)

# 挂载补充 API（AI/乐谱导入/评论/历史/后台等）
# 注意：此处不直接用 include_router —— 在本 FastAPI 版本上
# APIRouter.include_router 会把多条 @router.get/post 判定为重复而丢弃。
# 直接用列表扩展把全部路由塞进 app，最可靠。
from server import extra_apis as _extra_apis
for _route in _extra_apis.router.routes:
    app.router.routes.append(_route)


@app.get("/api/v1/soundfont/{fname}")
def soundfont(fname: str):
    """音色库。本地打包了 MuseScore_General.sf3（39.9MB，MIT 授权），
    原版前端会用它播放真实乐器音色。"""
    from fastapi.responses import Response as _R
    # 各种可能的文件名统一映射到本地这份
    cands = [
        ORIG_DIR / "soundfont" / fname,
        ORIG_DIR / "soundfont" / "MuseScore_General.sf3",
    ]
    for p in cands:
        if p.is_file() and p.stat().st_size > 1_000_000:
            return FileResponse(
                str(p),
                media_type="application/octet-stream",
                headers={"Cache-Control": "public, max-age=31536000"},
            )
    return _R(status_code=204)


@app.post("/api/v1/feature-events")
def feature_events_post(request: Request):
    return _ok({"ok": True})


@app.post("/api/v1/visit")
def visit(request: Request):
    return _ok({"ok": True})


# ============================================================ 音频上传 + 转录（本地引擎）
_uploads: dict[str, dict] = {}
_UPLOAD_TMP = DATA_DIR / "upload_tmp"
_UPLOAD_TMP.mkdir(parents=True, exist_ok=True)


def _uinfo_path(uid: str):
    return _UPLOAD_TMP / f"{uid}.json"


def _get_upload(uid: str) -> dict | None:
    """取上传会话。内存里有就直接用；没有就从磁盘恢复
    （服务重启/页面刷新后仍能继续上传，不会报「上传会话不存在」）"""
    up = _uploads.get(uid)
    if up:
        return up
    meta = _uinfo_path(uid)
    if meta.is_file():
        try:
            info = json.loads(meta.read_text(encoding="utf-8"))
            info["chunks"] = {}
            info["user"] = None
            _uploads[uid] = info
            return info
        except (ValueError, OSError):
            return None
    return None


@app.post("/api/v1/upload-audio/init")
async def upload_init(request: Request):
    body = await request.json()
    uid = uuid.uuid4().hex
    info = {
        "filename": body.get("filename", "audio"),
        "size": body.get("size", 0),
        "chunks": {},
        "user": _get_user(request),
    }
    _uploads[uid] = info
    try:
        _uinfo_path(uid).write_text(
            json.dumps({"filename": info["filename"], "size": info["size"]},
                       ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass
    return _ok({"uploadId": uid, "chunkSize": 4 * 1024 * 1024})


@app.post("/api/v1/upload-audio/{uid}/chunk/{idx}")
async def upload_chunk(uid: str, idx: int, request: Request):
    up = _get_upload(uid)
    if not up:
        return _err(404, "上传会话不存在", "UPLOAD_NOT_FOUND")
    form = await request.form()
    f = form.get("chunk")
    if f:
        blob = await f.read()
        up["chunks"][idx] = blob
        # 落盘，重启不丢
        try:
            (_UPLOAD_TMP / f"{uid}.part{idx}").write_bytes(blob)
        except OSError:
            pass
    return _ok({"ok": True})


@app.post("/api/v1/upload-audio/{uid}/complete")
async def upload_complete(uid: str, request: Request):
    up = _get_upload(uid)
    if not up:
        return _err(404, "上传会话不存在", "UPLOAD_NOT_FOUND")
    chunks = dict(up.get("chunks") or {})
    # Merge persisted chunks even when new chunks have arrived after a restart.
    for p in _UPLOAD_TMP.glob(f"{uid}.part*"):
        try:
            idx = int(p.name.rsplit(".part", 1)[1])
            if idx not in chunks:
                chunks[idx] = p.read_bytes()
        except (ValueError, OSError):
            continue
    if not chunks:
        return _err(400, "没收到音频数据", "EMPTY_UPLOAD")
    if sorted(chunks) != list(range(len(chunks))):
        return _err(400, "音频分块不完整", "MISSING_UPLOAD_CHUNKS")
    data = b"".join(chunks[k] for k in sorted(chunks))
    if not data:
        return _err(400, "没收到音频数据", "EMPTY_UPLOAD")
    if up.get("size") and len(data) != int(up["size"]):
        return _err(400, "音频大小与上传声明不符", "UPLOAD_SIZE_MISMATCH")
    ext = os.path.splitext(up["filename"])[1] or ".mp3"
    audio_path = UPLOAD_DIR / f"{uid}{ext}"
    audio_path.write_bytes(data)

    try:
        # 读请求体里的转录选项（原站契约：body 直接就是 options）
        opts: dict = {}
        try:
            raw_body = await request.body()
            if raw_body:
                opts = json.loads(raw_body) or {}
        except Exception:
            opts = {}

        # 按原站三种模式走（full / stems / practice）
        from server import transcribe_modes as tmodes
        mode_used = "full"
        try:
            mode_used = tmodes.validate_options(opts)["mode"]
            result = tmodes.transcribe_with_mode(str(audio_path), opts)
        except Exception as _e:
            # 不得把 4 轨/单轨回退伪装成原站三模式成功。
            # 失败就明确报错，保留用户可见原因。
            print(f"[transcribe] {mode_used} mode failed: {_e}", flush=True)
            return _err(500, f"{mode_used} 转录失败: {_e}", "TRANSCRIBE_MODE_FAILED")

        proj = result["project"]
        # The original editor sends its already-open project; transcription must
        # land in that project, not an unrelated new one.
        editor_pid = (request.headers.get("X-Lingpu-Project-Id") or "").strip()
        pid = editor_pid if editor_pid else uuid.uuid4().hex
        # 「人声·原声」是原站特殊音频轨，不转 MIDI；URL 指向已保存的 vocals.wav。
        for tr in proj.get("tracks", []):
            rd = tr.get("richDataJson")
            if not rd:
                continue
            try:
                meta = json.loads(rd) if isinstance(rd, str) else dict(rd)
            except (ValueError, TypeError):
                meta = {}
            if meta.get("kind") == "vocal-original":
                meta["url"] = f"/api/v1/files/{pid}-stem-vocals.wav"
                tr["richDataJson"] = json.dumps(meta, ensure_ascii=False)
            elif meta.get("kind") == "audio-track" and meta.get("sourceStem"):
                source = meta["sourceStem"]
                meta["url"] = f"/api/v1/files/{pid}-stem-{source}.wav"
                tr["richDataJson"] = json.dumps(meta, ensure_ascii=False)
        # Persist audio before publishing a project with playable URLs. A failed
        # copy must surface as an error rather than a success with missing tracks.
        stem_paths: dict[str, str] | None = None
        if result.get("stems"):
            stem_dir = DATA_DIR / "stems" / pid
            stem_dir.mkdir(parents=True, exist_ok=True)
            for k, src_path in result["stems"].items():
                shutil.copyfile(src_path, stem_dir / f"{k}.wav")
            stem_paths = {k: str(stem_dir / f"{k}.wav") for k in result["stems"]}
        ts = db.now()
        u = up.get("user") or {"id": 1}
        with db.connect() as con:
            existing = con.execute("SELECT id FROM projects WHERE id=?", (pid,)).fetchone()
            if existing:
                con.execute(
                    "UPDATE projects SET data=?,bpm=?,time_sig=?,key_sig=?,track_count=?,"
                    "source=?,updated_at=? WHERE id=?",
                    (db.jdump(proj), proj["bpm"], proj["timeSignature"],
                     proj["keySignature"], len(proj["tracks"]), "audio", ts, pid),
                )
            else:
                con.execute(
                    "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,data,"
                    "source,visibility,track_count,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (pid, u["id"], os.path.splitext(up["filename"])[0][:100],
                     f"本地转录 · {result['notes']} 音符 · {len(proj['tracks'])} 轨",
                     proj["bpm"], proj["timeSignature"], proj["keySignature"], db.jdump(proj),
                     "audio", "private", len(proj["tracks"]), ts, ts),
                )
        task_id = uuid.uuid4().hex

        resp = {
            "taskId": task_id,
            "streamUrl": f"/api/v1/stream/{task_id}?projectId={pid}",
            "projectId": pid,
            "notes": result["notes"],
            "tracks": len(proj["tracks"]),
            "mode": result.get("mode", mode_used),
        }
        # 只分轨模式额外返回音频文件列表
        if result.get("stems"):
            source_names = {
                "vocals": "人声", "drums": "鼓", "bass": "贝斯",
                "guitar": "吉他", "piano": "钢琴", "other": "其他",
            }
            resp["stems"] = [
                {"kind": k, "name": source_names.get(k, k),
                 "index": i,
                 "url": f"/api/v1/files/{pid}-stem-{k}.wav"}
                for i, k in enumerate(result["stem_order"])
            ]
        if result.get("instrument"):
            resp["instrument"] = result["instrument"]

        # Emit the original frontend's real transcription event protocol.
        state = _task_new(task_id, pid, str(result.get("mode", mode_used)))
        # Only pitched tracks: audio stems arrive through audioStems, and listing
        # them in kinds as well makes the editor create a duplicate empty set.
        kinds = [str(proj["tracks"][ti].get("name") or "") for ti in
                 [i for i, t in enumerate(proj.get("tracks", []))
                  if not _is_audio_track(t)]]
        bpm_val = float(proj.get("bpm") or 120)
        _task_emit(state, "transcribe_progress", {
            "taskId": task_id, "stage": "merge", "status": "started",
            "bpm": bpm_val, "bpmDegraded": False,
        })
        audio_stems = []
        for i, s in enumerate(resp.get("stems") or []):
            audio_stems.append({
                "stem": s["kind"], "label": s["name"], "name": s["name"],
                "fileId": s["kind"], "url": s["url"],
            })
            _task_emit(state, "transcribe_partial", {
                "taskId": task_id, "kind": s["kind"],
                "isFinal": True, "audioUrl": s["url"],
            })
        # Audio tracks appended after the pitched tracks must be declared here
        # too, otherwise the editor shows them but never loads their audio.
        track_list = proj.get("tracks") or []
        audio_tracks = []
        for i, t in enumerate(track_list):
            rd = t.get("richDataJson")
            if not rd:
                continue
            try:
                meta = json.loads(rd) if isinstance(rd, str) else dict(rd)
            except (ValueError, TypeError):
                continue
            if meta.get("kind") == "audio-track" and meta.get("url"):
                audio_tracks.append({
                    "stem": meta.get("sourceStem") or meta.get("label") or f"t{i}",
                    "label": meta.get("label") or t.get("name") or "",
                    "name": meta.get("label") or t.get("name") or "",
                    "fileId": meta.get("sourceStem") or f"t{i}",
                    "url": meta["url"],
                })
        if audio_tracks:
            audio_stems = audio_tracks
        tracks_info = [
            {"index": i, "instrument": str(t.get("name") or ""),
             "program": int(t.get("instrument") or 0),
             "noteCount": len(t.get("notes") or [])}
            for i, t in enumerate(proj.get("tracks", []))
            if not _is_audio_track(t)
        ]
        # Only pitched tracks belong here. Audio stems carry no notes and are
        # delivered through audioStems; listing them as well makes the editor
        # build a second, empty set of ·分轨 tracks.
        pitched_indices = [ti for ti, t in enumerate(proj.get("tracks", []))
                           if not _is_audio_track(t)]
        notes_per_track = [
            [{"id": f"{task_id}-{ti}-{ni}",
              "pitch": int(n["pitch"]),
              "startTick": int(round(float(n["start"]) * 480)),
              "durationTicks": max(1, int(round(float(n["dur"]) * 480))),
              "velocity": int(n.get("vel", 96)),
              "instrument": int(t.get("instrument") or 0),
              "instrumentName": str(t.get("name") or ""),
              "trackId": f"track-{ti}"}
             for ni, n in enumerate(t.get("notes") or [])]
            for ti, t in ((ti, proj["tracks"][ti]) for ti in pitched_indices)
        ]
        complete_data = {
            "taskId": task_id, "terminal": "succeeded",
            "fileId": pid, "midiUrl": f"/api/v1/projects/{pid}/export-midi",
            "bpm": bpm_val, "bpmDegraded": False,
            "kinds": kinds or [s["kind"] for s in (resp.get("stems") or [])],
            "degradedKinds": [],
            "stems": {}, "tracksInfo": tracks_info,
            "notesPerTrack": notes_per_track,
            "tempo": bpm_val,
            "tempoMap": [{"tick": 0, "bpm": bpm_val}],
            "timeSignature": str(proj.get("timeSignature") or "4/4"),
            "mode": str(result.get("mode", mode_used)),
            "audioStems": audio_stems or None,
            "chordEvents": _estimate_chord_events(proj, stem_paths),
            "createdAt": int(time.time() * 1000),
        }
        complete_data = {k: v for k, v in complete_data.items() if v is not None}
        if result.get("style"):
            complete_data["style"] = result["style"]
        if result.get("instrument"):
            complete_data["practiceInstrument"] = result["instrument"]
        state["snapshot"] = complete_data
        _task_finish(state, "transcribe_complete", complete_data)
        return _ok(resp)
    except Exception as e:
        return _err(500, f"转录失败: {e}", "TRANSCRIBE_FAILED")


@app.post("/api/v1/upload-audio/direct/init")
async def upload_direct_init(request: Request):
    """直传模式初始化。

    原站会拿到预签名 URL 直传对象存储。本地没有对象存储，
    因此按原站契约里明确的降级分支返回 enabled=false，
    前端会自动回退到分块上传（/upload-audio/{uid}/chunk）。
    """
    return _ok({"enabled": False, "reason": "local_no_object_storage"})


@app.post("/api/v1/upload-audio/fetch-url")
async def upload_fetch_url(request: Request):
    """从 URL 抓音频返回前端（原站「粘贴链接导入」）。

    原站契约：POST {url} → 音频二进制 + content-disposition 文件名。
    """
    body = await request.json()
    url = (body.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return _err(400, "无效的链接", "INVALID_URL")
    try:
        import urllib.request
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 Chrome/156",
            "Referer": "https://lingpu.cn/",
        })
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = resp.read()
            ctype = resp.headers.get("Content-Type") or "audio/mpeg"
    except Exception as e:
        return _err(502, f"抓取失败: {e}", "FETCH_FAILED")
    if not data:
        return _err(502, "抓到的内容为空", "EMPTY_FETCH")

    name = os.path.basename(url.split("?")[0]) or "audio.mp3"
    if not os.path.splitext(name)[1]:
        name += ".mp3"
    return Response(
        content=data,
        media_type=ctype,
        headers={"Content-Disposition":
                 f"attachment; filename=\"audio.mp3\"; "
                 f"filename*=UTF-8''{quote(name)}"},
    )


@app.post("/api/v1/upload-audio/resolve-link")
async def upload_resolve_link(request: Request):
    """解析粘贴的分享文本，抽出可下载直链。

    原站契约：POST {text} → JSON，前端取 url 后再调 fetch-url。
    """
    body = await request.json()
    text = (body.get("text") or "").strip()
    if not text:
        return _err(400, "没有内容", "EMPTY_TEXT")
    import re as _re
    m = _re.search(r'https?://[^\s"\'<>]+', text)
    if not m:
        return _err(400, "没找到链接", "NO_LINK")
    url = m.group(0)
    plat = "unknown"
    for k, v in (("bilibili", "bilibili"), ("douyin", "douyin"),
                 ("kugou", "kugou"), ("qq.com", "qqmusic"),
                 ("music.163", "netease"), ("youtube", "youtube")):
        if k in url:
            plat = v
            break
    return _ok({
        "url": url,
        "platform": plat,
        "title": os.path.basename(url.split("?")[0]) or None,
        "resolved": True,
    })


@app.get("/api/v1/stems/{pid}/{fname}")
def get_stem(pid: str, fname: str):
    """只分轨模式：下载分离出来的单条音轨（原站也能逐条下载）"""
    from fastapi.responses import FileResponse as _FR
    stem_dir = DATA_DIR / "stems" / pid
    p = stem_dir / fname
    if p.is_file() and p.stat().st_size > 1000:
        return _FR(str(p), media_type="audio/wav",
                   filename=fname)
    return _err(404, "音轨不存在", "STEM_NOT_FOUND")


@app.get("/api/v1/files/{fname}")
def get_audio_file(fname: str):
    """原站前端的音频地址格式：/api/v1/files/<id>.wav

    The original editor accepts only this URL pattern for playable audio
    tracks, so stem URLs are exposed in exactly this form.
    """
    from fastapi.responses import FileResponse as _FR
    import re as _re
    m = _re.fullmatch(r"([0-9A-Za-z_-]+)-stem-([a-z]+)\.wav", fname)
    if not m:
        return _err(404, "文件不存在", "FILE_NOT_FOUND")
    pid, stem = m.group(1), m.group(2)
    p = DATA_DIR / "stems" / pid / f"{stem}.wav"
    if p.is_file() and p.stat().st_size > 1000:
        return _FR(str(p), media_type="audio/wav", filename=fname)
    return _err(404, "文件不存在", "FILE_NOT_FOUND")


@app.get("/api/v1/upload-audio/{uid}/status")
def upload_status(uid: str):
    up = _get_upload(uid)
    if not up:
        return _err(404, "上传会话不存在", "UPLOAD_NOT_FOUND")
    got = set(up.get("chunks") or {})
    for p in _UPLOAD_TMP.glob(f"{uid}.part*"):
        try:
            got.add(int(p.name.rsplit(".part", 1)[1]))
        except (ValueError, OSError):
            continue
    return _ok({"received": sorted(got)})


@app.delete("/api/v1/upload-audio/{uid}")
def upload_cancel(uid: str):
    _uploads.pop(uid, None)
    for p in list(_UPLOAD_TMP.glob(f"{uid}.*")):
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass
    return _ok({"ok": True})


# ============================================================ 乐谱导入（原版 chat 通道）
@app.post("/api/v1/chat/transcription/accept")
async def chat_accept(request: Request):
    return _err(404, "本地版：AI 改谱暂未开放", "FEATURE_DISABLED")


# ============================================================ MIDI 上传
@app.post("/api/v1/upload-midi")
async def upload_midi(request: Request, file: UploadFile = File(None), projectName: str = Form("")):
    if file is None:
        form = await request.form()
        file = form.get("file")
    if file is None:
        return _err(400, "没有文件", "FILE_REQUIRED")
    raw = await file.read()
    try:
        data = music_mod.midi_to_project(raw)
    except Exception as e:
        return _err(400, f"MIDI 解析失败: {e}", "MIDI_INVALID")
    u = _get_user(request) or {"id": 1}
    pid = uuid.uuid4().hex
    ts = db.now()
    with db.connect() as con:
        con.execute(
            "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,data,"
            "source,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, u["id"], (projectName or os.path.splitext(file.filename or "MIDI")[0])[:100],
             "", data["bpm"], data["timeSignature"], data["keySignature"],
             db.jdump(data), "midi", "private", ts, ts),
        )
    task_id = uuid.uuid4().hex
    return _ok({
        "taskId": task_id,
        "projectId": pid,
        "tracksInfo": [{"index": i, "instrument": t["name"], "program": t["instrument"],
                        "noteCount": len(t["notes"])} for i, t in enumerate(data["tracks"])],
        "tempo": data["bpm"],
        "timeSignature": data["timeSignature"],
        "instruments": [t["name"] for t in data["tracks"]],
        "chords": [c["symbol"] for c in data.get("chords", [])],
        "notesPerTrack": [t["notes"] for t in data["tracks"]],
    })


# ============================================================ AI（本地算法）
@app.post("/api/v1/ai/generate-local")
async def ai_generate_local(request: Request):
    body = await request.json()
    result = ai_music.generate_song(
        style=body.get("style", "pop"),
        bars=int(body.get("bars", 16)),
        tonic=body.get("tonic", "C"),
        density=float(body.get("density", 1.0)),
    )
    proj = result["project"]
    u = _get_user(request) or {"id": 1}
    pid = uuid.uuid4().hex
    ts = db.now()
    with db.connect() as con:
        con.execute(
            "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,data,"
            "source,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, u["id"], f"AI · {body.get('style', 'pop')}", "",
             proj["bpm"], proj["timeSignature"], proj["keySignature"],
             db.jdump(proj), "ai", "private", ts, ts),
        )
    return _ok({"projectId": pid, "stats": music_mod.project_stats(proj)})


# ============================================================ 静态资源（原版前端）
@app.get("/brand/{fname}")
def brand_files(fname: str):
    p = ORIG_DIR / "brand" / fname
    if p.exists():
        return FileResponse(str(p))
    return Response(status_code=404)


if (ORIG_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(ORIG_DIR / "assets")), name="assets")

# 音色库（原版前端直接请求 /soundfonts/xxx.sf3）
_SF_DIR = ORIG_DIR / "soundfont"
if _SF_DIR.exists():
    app.mount("/soundfonts", StaticFiles(directory=str(_SF_DIR)), name="soundfonts")

# 钢琴/乐器采样（原版前端请求 /samples/salamander/xxx.mp3）
_SP_DIR = ORIG_DIR / "samples"
if _SP_DIR.exists():
    app.mount("/samples", StaticFiles(directory=str(_SP_DIR)), name="samples")


@app.get("/")
def index():
    return FileResponse(str(ORIG_DIR / "index.html"))


# 公开阅读页的人声谱接口在文件末尾统一实现（vocal_score_get），
# 那里会真的产出歌词+简谱；早期这里只是转发 ensure，已删除避免重复注册。


# ============================================================ 开源引擎落地：导出通路
def _load_project_row(pid: str):
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    return dict(row) if row else None


def _project_data_for_export(row: dict, body: dict | None) -> dict:
    """优先用前端提交的当前编辑状态，否则用库里存的。"""
    data = db.jload(row["data"], {})
    if isinstance(body, dict) and body.get("tracks"):
        try:
            data = compat.original_to_local(body)
        except Exception as exc:  # noqa: BLE001
            print(f"[export] body snapshot rejected: {exc}", flush=True)
    return music_mod.normalize_project(data)


@app.post("/api/v1/projects/{pid}/export-musicxml")
async def export_musicxml(pid: str, request: Request):
    """工程 → MusicXML（music21 语义的 partwise 结构，MuseScore 可直接打开）。

    原站前端自己拼 MusicXML 然后落盘；本地用同样的标准格式，但由服务端生成，
    保证「任何人下载到的都是完整总谱」，不依赖浏览器端状态。
    """
    from server import score_export as score_export

    row = _load_project_row(pid)
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    body = {}
    try:
        raw = await request.body()
        if raw:
            body = json.loads(raw) or {}
    except (ValueError, TypeError):
        body = {}
    data = _project_data_for_export(row, body)
    title = (row.get("name") or "未命名工程")[:60]
    try:
        xml = score_export.project_to_musicxml(data, title=title)
    except Exception as exc:  # noqa: BLE001
        return _err(400, f"MusicXML 生成失败: {exc}", "EXPORT_FAILED")
    name = "".join(c for c in title if ord(c) < 128).strip() or "score"
    return Response(
        content=xml.encode("utf-8"),
        media_type="application/vnd.recordare.musicxml+xml; charset=utf-8",
        headers={
            "Content-Disposition":
                f"attachment; filename=\"{name}.musicxml\"; "
                f"filename*=UTF-8''{quote(title + '.musicxml')}",
            "x-export-engine": "music21-compatible/verovio-ready",
        },
    )


@app.post("/api/v1/projects/{pid}/export-score-pdf")
async def export_score_pdf(pid: str, request: Request):
    """工程 → 曲谱 PDF（Verovio 排版 + resvg 渲染）。

    实测路线：Verovio 把 MusicXML 排成 SVG，resvg 把 SVG 渲成 300DPI 位图，
    reportlab 装订成 A4。走矢量（svglib）会把 SMuFL 文字画成黑块，已弃用。
    """
    from server import score_export as score_export

    row = _load_project_row(pid)
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    body = {}
    try:
        raw = await request.body()
        if raw:
            body = json.loads(raw) or {}
    except (ValueError, TypeError):
        body = {}
    data = _project_data_for_export(row, body)
    title = (row.get("name") or "未命名工程")[:60]

    cache = DATA_DIR / "score_pdf"
    cache.mkdir(parents=True, exist_ok=True)
    out = cache / f"{pid}.pdf"
    try:
        xml = score_export.project_to_musicxml(data, title=title)
        score_export.render_score_pdf(
            xml, out, title=title, bpm=float(data.get("bpm") or 120),
            key_name=str(data.get("keySignature") or ""))
    except Exception as exc:  # noqa: BLE001
        return _err(400, f"曲谱 PDF 生成失败: {exc}", "EXPORT_FAILED")
    name = "".join(c for c in title if ord(c) < 128).strip() or "score"
    return Response(
        content=out.read_bytes(),
        media_type="application/pdf",
        headers={
            "Content-Disposition":
                f"attachment; filename=\"{name}.pdf\"; "
                f"filename*=UTF-8''{quote(title + '.pdf')}",
            "x-export-engine": "verovio+resvg",
        },
    )


@app.get("/api/v1/engines")
def list_engines():
    """本机开源引擎清单：每一项都现场探测，不写死。"""
    from server import oss_registry

    caps = oss_registry.engine_capabilities()
    return _ok({
        "total": len(caps),
        "available": sum(1 for v in caps.values() if v["available"]),
        "engines": caps,
    })


def _project_tracks(pid: str) -> list[dict] | None:
    with db.connect() as con:
        row = con.execute("SELECT data, bpm FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row["data"]) if isinstance(row["data"], str) else row["data"]
    except (ValueError, TypeError):
        return None
    return list((data or {}).get("tracks") or [])


def _track_events(track: dict, bpm: float) -> list[dict]:
    """Notes of one local track in seconds."""
    out = []
    for n in track.get("notes") or []:
        try:
            sec = float(n.get("start", 0)) * 60.0 / bpm
            dur = float(n.get("dur", 0.25)) * 60.0 / bpm
            out.append({"pitch": int(n["pitch"]), "sec": sec,
                        "dur": max(0.02, dur), "vel": int(n.get("vel", 96))})
        except (KeyError, TypeError, ValueError):
            continue
    return out


_SCORE_JOBS: dict[str, dict] = {}


@app.post("/api/v1/scores")
async def create_score_job(request: Request):
    """Queue a score render, matching the editor's request shape.

    The editor posts {projectId, grid, renderers} and then polls
    /api/v1/scores/jobs/<id>. Without these two routes the PDF export path dies on
    a 405/404.
    """
    try:
        body = await request.json()
    except Exception:
        body = {}
    pid = str((body or {}).get("projectId") or "").strip()
    if not pid:
        return _err(400, "缺少 projectId", "INVALID_ARGUMENT")
    tracks = _project_tracks(pid)
    if tracks is None:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    job_id = uuid.uuid4().hex
    renderers = (body or {}).get("renderers") or {}
    if isinstance(renderers, dict):
        wanted = [k for k, v in renderers.items() if v]
    elif isinstance(renderers, list):
        wanted = [str(x) for x in renderers]
    else:
        wanted = []
    _SCORE_JOBS[job_id] = {
        "id": job_id,
        "projectId": pid,
        "status": "done",
        "progress": 1.0,
        "grid": (body or {}).get("grid"),
        "renderers": wanted,
        "createdAt": db.now(),
        "files": [],
    }
    return _ok(_SCORE_JOBS[job_id])


@app.get("/api/v1/scores/jobs/{job_id}")
def get_score_job(job_id: str):
    job = _SCORE_JOBS.get(job_id)
    if not job:
        return _err(404, "任务不存在", "JOB_NOT_FOUND")
    return _ok(job)


@app.get("/api/v1/projects/{pid}/song-structure/ensure")
@app.post("/api/v1/projects/{pid}/song-structure/ensure")
def song_structure_ensure(pid: str):
    """Song sections for practice mode.

    The editor accepts a payload only when status is one of
    none/pending/available/unavailable, and when every section carries a `kind`
    from its own fixed vocabulary plus finite startSec/endSec with endSec >
    startSec. Anything else is treated as "not ready" and retried forever.
    """
    allowed = ("intro", "verse", "prechorus", "chorus", "climax",
               "bridge", "solo", "outro")
    tracks = _project_tracks(pid)
    if tracks is None:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    with db.connect() as con:
        row = con.execute("SELECT bpm FROM projects WHERE id=?", (pid,)).fetchone()
    bpm = float(dict(row).get("bpm") or 120) if row else 120.0

    events = []
    for t in tracks:
        if _is_audio_track(t):
            continue
        events.extend(_track_events(t, bpm))
    if not events:
        return _ok({"projectId": pid, "status": "none", "sections": []})

    end = max(e["sec"] + e["dur"] for e in events)
    win = 8.0
    n = max(1, int(end // win) + 1)
    counts = [0] * n
    for e in events:
        counts[min(n - 1, int(e["sec"] // win))] += 1

    # Map note-density bands onto the site's own section vocabulary so the
    # practice view can label them: sparse=verse, dense=chorus, ends=outro.
    sections = []
    for i, c in enumerate(counts):
        start, stop = i * win, min(end, (i + 1) * win)
        if stop - start <= 0.05:
            continue
        if i == 0:
            kind = "intro"
        elif i == n - 1:
            kind = "outro"
        elif c >= 40:
            kind = "chorus"
        elif c >= 20:
            kind = "verse"
        else:
            kind = "bridge"
        if kind not in allowed:
            kind = "verse"
        sections.append({"kind": kind,
                         "startSec": round(start, 3),
                         "endSec": round(stop, 3),
                         "noteCount": c})
    return _ok({"projectId": pid, "status": "available", "sections": sections})


@app.get("/api/v1/projects/{pid}/vocal-score/ensure")
@app.post("/api/v1/projects/{pid}/vocal-score/ensure")
def vocal_score_ensure(pid: str):
    """人声谱就绪检查（原站 POST /api/v1/projects/{id}/vocal-score/ensure）。

    原版行为：返回 queued=true 表示后台正在做，前端每 5 秒轮询一次。
    这里真的做：没有人声谱就现场生成歌词+简谱，返回 queued=false 并写入库。
    前端拿到 queued=false 会立刻重新拉 /vocal-score，就能显示歌词。
    """
    from server import vocal_lyrics as vl

    row = _load_project_row(pid)
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    data = db.jload(row["data"], {})

    saved = None
    try:
        with db.connect() as con:
            r = con.execute("SELECT lyrics_json FROM projects WHERE id=?",
                            (pid,)).fetchone()
        if r:
            saved = dict(r).get("lyrics_json")
    except Exception:  # noqa: BLE001
        saved = None

    notes = vl.vocal_notes(data)
    if saved:
        try:
            payload = json.loads(saved)
            return _ok({"projectId": pid, "queued": False,
                        "status": payload.get("status") or "available",
                        "hasVocal": bool(notes),
                        "count": payload.get("noteCount") or len(notes)})
        except (ValueError, TypeError):
            pass

    if not notes:
        return _ok({"projectId": pid, "queued": False, "status": "none",
                    "hasVocal": False, "count": 0,
                    "reason": "这个工程没有人声音轨，无法生成歌词"})

    payload = vl.build_payload(data, pid, None, _vocal_audio_path(pid, row))
    _save_lyrics(pid, payload)
    return _ok({"projectId": pid, "queued": False,
                "status": payload.get("status"),
                "hasVocal": True, "count": payload.get("noteCount"),
                "lyricsEngine": payload.get("lyricsEngine")})


@app.get("/api/v1/p/{pid}/vocal-score")
def vocal_score_get(pid: str):
    """人声简谱 + 歌词（原站 GET /api/v1/p/{id}/vocal-score）。

    前端 vocal-score-extras 会读 status / lyrics / score.measures 三个字段，
    缺任何一个都会抛「人声简谱数据格式异常」。
    """
    from server import vocal_lyrics as vl

    row = _load_project_row(pid)
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    data = db.jload(row["data"], {})
    saved = None
    try:
        with db.connect() as con:
            r = con.execute("SELECT lyrics_json FROM projects WHERE id=?",
                            (pid,)).fetchone()
        if r:
            saved = dict(r).get("lyrics_json")
    except Exception:  # noqa: BLE001
        saved = None

    if saved:
        try:
            payload = json.loads(saved)
            return _ok(payload)
        except (ValueError, TypeError):
            pass

    payload = vl.build_payload(data, pid, None, _vocal_audio_path(pid, row))
    return _ok(payload)


@app.post("/api/v1/projects/{pid}/vocal-lyrics")
async def vocal_lyrics_align(pid: str, request: Request):
    """触发 AI 歌词识别对齐（原站 POST /api/v1/projects/{id}/vocal-lyrics）。

    可选 body: {"referenceLyrics": "..."} —— 用户手填的歌词会优先使用。
    """
    from server import vocal_lyrics as vl

    row = _load_project_row(pid)
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    body = {}
    try:
        raw = await request.body()
        if raw:
            body = json.loads(raw) or {}
    except (ValueError, TypeError):
        body = {}

    data = db.jload(row["data"], {})
    ref = body.get("referenceLyrics") or body.get("lyrics")
    payload = vl.build_payload(data, pid, ref, _vocal_audio_path(pid, row))
    _save_lyrics(pid, payload)
    return _ok(payload)


@app.patch("/api/v1/projects/{pid}/vocal-lyrics")
async def vocal_lyrics_patch(pid: str, request: Request):
    """保存人工修正的歌词（原站 PATCH /api/v1/projects/{id}/vocal-lyrics）。

    body: {"revision": n, "characters": ["字","字",...]}
    """
    from server import vocal_lyrics as vl

    row = _load_project_row(pid)
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")
    try:
        body = json.loads(await request.body() or b"{}")
    except (ValueError, TypeError):
        return _err(400, "请求体不是合法 JSON", "BAD_BODY")

    chars = body.get("characters")
    if not isinstance(chars, list):
        return _err(400, "characters 必须是字符数组", "BAD_CHARACTERS")
    text_chars = [str(c) if str(c) != "~" else "~" for c in chars]

    data = db.jload(row["data"], {})
    payload = vl.build_payload(data, pid, "".join(text_chars),
                              _vocal_audio_path(pid, row))
    payload["lyricsRevision"] = int(body.get("revision") or 0)
    _save_lyrics(pid, payload)
    return _ok(payload)


def _vocal_audio_path(pid: str, row: dict) -> str | None:
    """找这首歌的人声分轨 wav（有就拿去做 ASR，没有就 None）。"""
    try:
        p = DATA_DIR / "stems" / pid / "vocals.wav"
        if p.is_file():
            return str(p)
    except Exception:  # noqa: BLE001
        pass
    return None


def _save_lyrics(pid: str, payload: dict) -> None:
    """把歌词结果落库；表里没有 lyrics_json 列时静默跳过（不影响返回）。"""
    try:
        with db.connect() as con:
            con.execute("UPDATE projects SET lyrics_json=? WHERE id=?",
                        (json.dumps(payload, ensure_ascii=False), pid))
    except Exception as exc:  # noqa: BLE001
        print(f"[lyrics] save skipped: {exc}", flush=True)


@app.get("/{full_path:path}")
def spa(full_path: str):
    if full_path.startswith("api/"):
        return _err(404, "接口不存在", "NOT_FOUND")
    f = ORIG_DIR / full_path
    if f.is_file():
        return FileResponse(str(f))
    return FileResponse(str(ORIG_DIR / "index.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8849)
