"""Lingpu-Free 主程序：FastAPI 应用，提供全部 REST 接口。"""
from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import (
    Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import auth, db, music as music_mod, engines, ai_music
from .config import (
    APP_NAME, APP_VERSION, BASE_DIR, DATA_DIR, EXPORT_DIR, HOST, PORT,
    MAX_AUDIO_MB, MAX_IMAGE_MB, MAX_MIDI_MB, MAX_PDF_MB,
    ALLOWED_AUDIO, ALLOWED_IMAGE, ALLOWED_MIDI, ALLOWED_SCORE,
    UPLOAD_DIR, PROJECT_DIR,
)

app = FastAPI(title=APP_NAME, version=APP_VERSION)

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


# ============================================================ 工具
def _err(code: int, msg: str) -> HTTPException:
    return HTTPException(status_code=code, detail=msg)


def _ext(name: str) -> str:
    return os.path.splitext(name or "")[1].lower()


async def _save_upload(upload: UploadFile, kind: str, user_id: int,
                       allowed: set[str], max_mb: int) -> tuple[str, str, int]:
    ext = _ext(upload.filename or "")
    if ext not in allowed:
        raise _err(400, f"不支持的文件类型 {ext}，允许：{', '.join(sorted(allowed))}")

    fid = uuid.uuid4().hex
    dest = UPLOAD_DIR / f"{fid}{ext}"
    size = 0
    with dest.open("wb") as f:
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > max_mb * 1024 * 1024:
                f.close()
                dest.unlink(missing_ok=True)
                raise _err(413, f"文件超过 {max_mb}MB 限制")
            f.write(chunk)

    if size == 0:
        dest.unlink(missing_ok=True)
        raise _err(400, "文件是空的")

    with db.connect() as con:
        con.execute(
            "INSERT INTO files(id,user_id,kind,filename,path,size,mime,created_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (fid, user_id, kind, upload.filename or f"{fid}{ext}", str(dest),
             size, upload.content_type or "", db.now()),
        )
    return fid, str(dest), size


# ============================================================ 健康 / 能力
@app.get("/api/health")
def health():
    omr_ok, omr_msg = engines.omr_available()
    aud_ok, aud_msg = engines.audio_available()
    return {
        "ok": True,
        "app": APP_NAME,
        "version": APP_VERSION,
        "capabilities": {
            "omr": {"available": omr_ok, "message": omr_msg, "engine": "homr (ONNX)"},
            "audio": {"available": aud_ok, "message": aud_msg, "engine": "librosa pYIN"},
            "midi": {"available": True, "engine": "mido"},
            "musicxml": {"available": True, "engine": "music21"},
            "ai": {"available": True, "engine": "本地算法（马尔可夫/规则）"},
        },
    }


# ============================================================ 认证
@app.post("/api/auth/register")
def register(payload: dict):
    username = (payload.get("username") or "").strip()
    password = payload.get("password") or ""
    display = (payload.get("display") or username).strip()

    if not (3 <= len(username) <= 32):
        raise _err(400, "用户名需 3-32 个字符")
    if len(password) < 6:
        raise _err(400, "密码至少 6 位")

    with db.connect() as con:
        exists = con.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        if exists:
            raise _err(409, "这个用户名已被占用")
        cur = con.execute(
            "INSERT INTO users(username,password,display,created_at) VALUES(?,?,?,?)",
            (username, auth.hash_password(password), display, db.now()),
        )
        uid = cur.lastrowid

    token = auth.create_token(uid, username)
    return {"token": token, "user": {"id": uid, "username": username, "display": display}}


@app.post("/api/auth/login")
def login(payload: dict):
    username = (payload.get("username") or "").strip()
    password = payload.get("password") or ""
    with db.connect() as con:
        row = con.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if not row or not auth.verify_password(password, row["password"]):
        raise _err(401, "用户名或密码不对")
    token = auth.create_token(row["id"], row["username"])
    return {
        "token": token,
        "user": {"id": row["id"], "username": row["username"], "display": row["display"]},
    }


@app.get("/api/auth/me")
def me(user: dict = Depends(auth.current_user)):
    return {"user": {"id": user["id"], "username": user["username"],
                     "display": user["display"]}}


# ============================================================ 工程
@app.get("/api/projects")
def list_projects(user: dict = Depends(auth.current_user)):
    with db.connect() as con:
        rows = con.execute(
            "SELECT id,name,description,bpm,time_sig,source,visibility,created_at,updated_at,data"
            " FROM projects WHERE user_id=? ORDER BY updated_at DESC", (user["id"],)
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        data = db.jload(d.pop("data"), {}) or {}
        st = music_mod.project_stats(data)
        d.update(st)
        out.append(d)
    return {"projects": out}


@app.post("/api/projects")
def create_project(payload: dict, user: dict = Depends(auth.current_user)):
    name = (payload.get("name") or "未命名工程").strip()[:120]
    data = payload.get("data") or music_mod.new_project_data()
    data = music_mod.normalize_project(data)

    pid = uuid.uuid4().hex
    ts = db.now()
    with db.connect() as con:
        con.execute(
            "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,data,"
            "source,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, user["id"], name, payload.get("description", ""),
             data["bpm"], data["timeSignature"], data["keySignature"],
             db.jdump(data), payload.get("source", "manual"),
             payload.get("visibility", "private"), ts, ts),
        )
    return {"id": pid, "name": name}


@app.get("/api/projects/{pid}")
def get_project(pid: str, user: dict = Depends(auth.current_user)):
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        raise _err(404, "工程不存在")
    d = dict(row)
    # 私有工程只有作者能看
    if d["visibility"] != "public" and d["user_id"] != user["id"]:
        raise _err(403, "没有权限查看这个工程")
    data = music_mod.normalize_project(db.jload(d["data"], {}))
    d["data"] = data
    d["stats"] = music_mod.project_stats(data)
    d["isOwner"] = d["user_id"] == user["id"]
    d.pop("data_raw", None)
    return d


@app.put("/api/projects/{pid}")
def update_project(pid: str, payload: dict, user: dict = Depends(auth.current_user)):
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not row:
            raise _err(404, "工程不存在")
        if row["user_id"] != user["id"]:
            raise _err(403, "只能修改自己的工程")

        sets, args = [], []
        if "name" in payload:
            sets.append("name=?"); args.append(str(payload["name"])[:120])
        if "description" in payload:
            sets.append("description=?"); args.append(str(payload["description"])[:2000])
        if "visibility" in payload:
            v = payload["visibility"]
            if v not in ("private", "public"):
                raise _err(400, "visibility 只能是 private 或 public")
            sets.append("visibility=?"); args.append(v)
        if "data" in payload:
            data = music_mod.normalize_project(payload["data"])
            sets.append("data=?"); args.append(db.jdump(data))
            sets.append("bpm=?"); args.append(data["bpm"])
            sets.append("time_sig=?"); args.append(data["timeSignature"])
            sets.append("key_sig=?"); args.append(data["keySignature"])

        if not sets:
            return {"ok": True, "updated": False}

        sets.append("updated_at=?"); args.append(db.now())
        args.append(pid)
        con.execute(f"UPDATE projects SET {','.join(sets)} WHERE id=?", args)

    return {"ok": True, "updated": True, "at": db.now()}


@app.delete("/api/projects/{pid}")
def delete_project(pid: str, user: dict = Depends(auth.current_user)):
    with db.connect() as con:
        row = con.execute("SELECT user_id FROM projects WHERE id=?", (pid,)).fetchone()
        if not row:
            raise _err(404, "工程不存在")
        if row["user_id"] != user["id"]:
            raise _err(403, "只能删除自己的工程")
        con.execute("DELETE FROM projects WHERE id=?", (pid,))
    return {"ok": True}


@app.post("/api/projects/{pid}/duplicate")
def duplicate_project(pid: str, user: dict = Depends(auth.current_user)):
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not row:
            raise _err(404, "工程不存在")
        if row["visibility"] != "public" and row["user_id"] != user["id"]:
            raise _err(403, "没有权限复制这个工程")
        new_id = uuid.uuid4().hex
        ts = db.now()
        con.execute(
            "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,data,"
            "source,visibility,license,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (new_id, user["id"], row["name"] + "（副本）", row["description"],
             row["bpm"], row["time_sig"], row["key_sig"], row["data"],
             row["source"], "private", row["license"], ts, ts),
        )
    return {"id": new_id}


# ============================================================ MIDI 导入导出
@app.post("/api/projects/{pid}/export/midi")
@app.get("/api/projects/{pid}/export/midi")
def export_midi(pid: str, request: Request, user: dict = Depends(auth.current_user)):
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        raise _err(404, "工程不存在")
    if row["visibility"] != "public" and row["user_id"] != user["id"]:
        raise _err(403, "没有权限导出这个工程")

    data = music_mod.normalize_project(db.jload(row["data"], {}))
    raw = music_mod.project_to_midi(data)
    fname = f"{row['name']}.mid".replace("/", "_").replace("\\", "_")
    return Response(
        content=raw,
        media_type="audio/midi",
        headers={
            "Content-Disposition": f"attachment; filename=score.mid; filename*=UTF-8''{_urlq(fname)}",
            "Content-Length": str(len(raw)),
        },
    )


def _urlq(s: str) -> str:
    from urllib.parse import quote
    return quote(s, safe="")


@app.post("/api/import/midi")
async def import_midi(file: UploadFile = File(...), user: dict = Depends(auth.current_user)):
    fid, path, size = await _save_upload(file, "midi", user["id"], ALLOWED_MIDI, MAX_MIDI_MB)
    raw = Path(path).read_bytes()
    try:
        data = music_mod.midi_to_project(raw)
    except Exception as e:
        raise _err(400, f"MIDI 解析失败：{e}")

    if not data["tracks"] or not any(t["notes"] for t in data["tracks"]):
        raise _err(400, "这个 MIDI 里没有音符")

    pid = uuid.uuid4().hex
    name = os.path.splitext(file.filename or "导入的MIDI")[0][:100]
    ts = db.now()
    with db.connect() as con:
        con.execute(
            "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,data,"
            "source,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, user["id"], name, "", data["bpm"], data["timeSignature"],
             data["keySignature"], db.jdump(data), "midi", "private", ts, ts),
        )
    return {"projectId": pid, "stats": music_mod.project_stats(data)}


@app.post("/api/import/musicxml")
async def import_musicxml(file: UploadFile = File(...), user: dict = Depends(auth.current_user)):
    ext = _ext(file.filename or "")
    if ext not in {".xml", ".musicxml", ".mxl"}:
        raise _err(400, "只支持 .xml / .musicxml / .mxl")
    raw = await file.read()
    try:
        if ext == ".mxl":
            data = music_mod.musicxml_to_project(raw.decode("utf-8", errors="replace"))
        else:
            data = music_mod.musicxml_to_project(raw.decode("utf-8", errors="replace"))
    except Exception as e:
        raise _err(400, f"MusicXML 解析失败：{e}")

    pid = uuid.uuid4().hex
    ts = db.now()
    with db.connect() as con:
        con.execute(
            "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,data,"
            "source,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, user["id"], os.path.splitext(file.filename or "乐谱")[0][:100], "",
             data["bpm"], data["timeSignature"], data["keySignature"],
             db.jdump(data), "omr", "private", ts, ts),
        )
    return {"projectId": pid, "stats": music_mod.project_stats(data)}


# ============================================================ 乐谱识别 OMR
@app.post("/api/omr/recognize")
async def omr_recognize(
    files: list[UploadFile] = File(...),
    name: str = Form("识谱工程"),
    user: dict = Depends(auth.current_user),
):
    ok, msg = engines.omr_available()
    if not ok:
        raise _err(503, f"识谱引擎不可用：{msg}")

    work = Path(PROJECT_DIR) / f"omr_{uuid.uuid4().hex}"
    work.mkdir(parents=True, exist_ok=True)

    images: list[str] = []
    try:
        for f in files:
            ext = _ext(f.filename or "")
            if ext == ".pdf":
                pdf_dest = work / (f.filename or "input.pdf")
                with pdf_dest.open("wb") as fh:
                    fh.write(await f.read())
                if pdf_dest.stat().st_size > MAX_PDF_MB * 1024 * 1024:
                    raise _err(413, f"PDF 超过 {MAX_PDF_MB}MB")
                pages = engines.pdf_to_images(str(pdf_dest), str(work))
                images.extend(pages)
            elif ext in ALLOWED_IMAGE:
                dest = work / (f.filename or f"img{len(images)}{ext}")
                with dest.open("wb") as fh:
                    fh.write(await f.read())
                if dest.stat().st_size > MAX_IMAGE_MB * 1024 * 1024:
                    raise _err(413, f"图片超过 {MAX_IMAGE_MB}MB")
                images.append(str(dest))
            else:
                raise _err(400, f"不支持的类型 {ext}，请传 PNG/JPG/PDF")

        if not images:
            raise _err(400, "没有可处理的页面")

        result = engines.recognize_score(images)
        data = result["project"]

        if not data["tracks"] or not any(t["notes"] for t in data["tracks"]):
            raise _err(422, "没有识别出音符，请换一张更清晰的谱子")

        pid = uuid.uuid4().hex
        ts = db.now()
        with db.connect() as con:
            con.execute(
                "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,data,"
                "source,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, user["id"], name[:120], f"由 {result['pages']} 页乐谱识别", data["bpm"],
                 data["timeSignature"], data["keySignature"], db.jdump(data),
                 "omr", "private", ts, ts),
            )

        return {
            "projectId": pid,
            "pages": result["pages"],
            "engine": result["engine"],
            "stats": music_mod.project_stats(data),
        }
    finally:
        # 清理临时工作目录（上传的原始大文件不必长期保留）
        shutil.rmtree(work, ignore_errors=True)


# ============================================================ 音频转录
@app.post("/api/audio/transcribe")
async def audio_transcribe(
    file: UploadFile = File(...),
    name: str = Form("音频转录"),
    bpm: float | None = Form(None),
    user: dict = Depends(auth.current_user),
):
    ok, msg = engines.audio_available()
    if not ok:
        raise _err(503, f"音频引擎不可用：{msg}")

    fid, path, size = await _save_upload(file, "audio", user["id"], ALLOWED_AUDIO, MAX_AUDIO_MB)
    try:
        info = engines.audio_info(path)
        result = engines.transcribe_audio(path, bpm_hint=bpm)
        data = result["project"]

        if not data["tracks"] or not data["tracks"][0]["notes"]:
            raise _err(422, "没有从音频里提取到音符，试试更清晰的单声部录音")

        pid = uuid.uuid4().hex
        ts = db.now()
        with db.connect() as con:
            con.execute(
                "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,data,"
                "source,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, user["id"], name[:120],
                 f"音频转录 · {result['notes']} 个音符 · {info.get('durationSec',0)}秒",
                 data["bpm"], data["timeSignature"], data["keySignature"], db.jdump(data),
                 "audio", "private", ts, ts),
            )
        return {
            "projectId": pid,
            "engine": result["engine"],
            "notes": result["notes"],
            "durationSec": result["durationSec"],
            "bpm": result["bpm"],
            "audio": info,
            "stats": music_mod.project_stats(data),
        }
    finally:
        pass


@app.post("/api/audio/info")
async def audio_info_api(file: UploadFile = File(...), user: dict = Depends(auth.current_user)):
    fid, path, size = await _save_upload(file, "audio", user["id"], ALLOWED_AUDIO, MAX_AUDIO_MB)
    return {"fileId": fid, "size": size, **engines.audio_info(path)}


# ============================================================ AI 音乐
@app.post("/api/ai/generate")
def ai_generate(payload: dict, user: dict = Depends(auth.current_user)):
    style = payload.get("style", "pop")
    bars = max(1, min(64, int(payload.get("bars", 16))))
    tonic = payload.get("tonic", "C")
    density = float(payload.get("density", 1.0))
    seed = payload.get("seed")
    result = ai_music.generate_song(
        style=style, bars=bars, tonic=tonic, density=density,
        seed=int(seed) if seed is not None else None,
        with_bass=bool(payload.get("withBass", True)),
        with_drums=bool(payload.get("withDrums", True)),
    )
    data = result["project"]

    pid = uuid.uuid4().hex
    ts = db.now()
    nm = payload.get("name") or f"AI 生成 · {style}"
    with db.connect() as con:
        con.execute(
            "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,data,"
            "source,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, user["id"], nm[:120], f"AI 生成 · {style} · {bars} 小节",
             data["bpm"], data["timeSignature"], data["keySignature"], db.jdump(data),
             "ai", "private", ts, ts),
        )
    return {"projectId": pid, "stats": music_mod.project_stats(data), "seed": result["seed"]}


@app.post("/api/ai/rewrite-region")
def ai_rewrite_region(payload: dict, user: dict = Depends(auth.current_user)):
    pid = payload.get("projectId")
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        raise _err(404, "工程不存在")
    if row["user_id"] != user["id"]:
        raise _err(403, "只能改自己的工程")

    data = music_mod.normalize_project(db.jload(row["data"], {}))
    result = ai_music.rewrite_region(
        data,
        int(payload.get("trackIndex", 0)),
        float(payload.get("start", 0)),
        float(payload.get("end", 4)),
        float(payload.get("density", 1.0)),
        payload.get("seed"),
    )
    return {"project": result["project"], "inserted": result["inserted"]}


@app.post("/api/ai/rewrite-track")
def ai_rewrite_track(payload: dict, user: dict = Depends(auth.current_user)):
    pid = payload.get("projectId")
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        raise _err(404, "工程不存在")
    if row["user_id"] != user["id"]:
        raise _err(403, "只能改自己的工程")

    data = music_mod.normalize_project(db.jload(row["data"], {}))
    result = ai_music.rewrite_track(
        data, int(payload.get("trackIndex", 0)),
        float(payload.get("density", 1.0)), payload.get("seed"),
    )
    return {"project": result["project"], "notes": result["notes"]}


@app.post("/api/ai/harmonize")
def ai_harmonize(payload: dict, user: dict = Depends(auth.current_user)):
    data = payload.get("data")
    if not data:
        pid = payload.get("projectId")
        with db.connect() as con:
            row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not row:
            raise _err(404, "工程不存在")
        data = db.jload(row["data"], {})
    result = ai_music.harmonize(data)
    return {"project": result["project"], "chords": result["chords"]}


@app.post("/api/ai/style")
def ai_style(payload: dict, user: dict = Depends(auth.current_user)):
    data = payload.get("data")
    result = ai_music.style_transfer(data, payload.get("style", "pop"))
    return {"project": result["project"], "bpm": result["bpm"]}


# ============================================================ 曲谱广场
@app.get("/api/square")
def square(q: str = Query(""), sort: str = Query("hot"),
           limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0),
           user: dict = Depends(auth.current_user)):
    order = "updated_at DESC"
    if sort == "hot":
        order = "updated_at DESC"
    with db.connect() as con:
        if q.strip():
            rows = con.execute(
                f"SELECT id,name,description,bpm,time_sig,source,license,updated_at,data "
                f"FROM projects WHERE visibility='public' "
                f"AND (name LIKE ? OR description LIKE ?) ORDER BY {order} LIMIT ? OFFSET ?",
                (f"%{q.strip()}%", f"%{q.strip()}%", limit, offset),
            ).fetchall()
        else:
            rows = con.execute(
                f"SELECT id,name,description,bpm,time_sig,source,license,updated_at,data "
                f"FROM projects WHERE visibility='public' ORDER BY {order} LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()

    items = []
    for r in rows:
        d = dict(r)
        data = db.jload(d.pop("data"), {}) or {}
        st = music_mod.project_stats(data)
        d.update(st)
        items.append(d)
    return {"items": items, "count": len(items)}


@app.post("/api/projects/{pid}/publish")
def publish_project(pid: str, payload: dict, user: dict = Depends(auth.current_user)):
    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not row:
            raise _err(404, "工程不存在")
        if row["user_id"] != user["id"]:
            raise _err(403, "只能公开自己的工程")
        lic = (payload.get("license") or "").strip()
        if not lic:
            raise _err(400, "公开到曲谱广场必须填写授权信息（如：原创/CC0/CC-BY/公有领域）")
        con.execute(
            "UPDATE projects SET visibility='public', license=?, updated_at=? WHERE id=?",
            (lic[:200], db.now(), pid),
        )
    return {"ok": True}


@app.post("/api/projects/{pid}/unpublish")
def unpublish_project(pid: str, user: dict = Depends(auth.current_user)):
    with db.connect() as con:
        row = con.execute("SELECT user_id FROM projects WHERE id=?", (pid,)).fetchone()
        if not row:
            raise _err(404, "工程不存在")
        if row["user_id"] != user["id"]:
            raise _err(403, "只能下架自己的工程")
        con.execute("UPDATE projects SET visibility='private', updated_at=? WHERE id=?",
                    (db.now(), pid))
    return {"ok": True}


# ============================================================ 收藏 / 评论
@app.post("/api/favorites/{pid}")
def toggle_favorite(pid: str, user: dict = Depends(auth.current_user)):
    with db.connect() as con:
        p = con.execute("SELECT id FROM projects WHERE id=?", (pid,)).fetchone()
        if not p:
            raise _err(404, "工程不存在")
        ex = con.execute("SELECT 1 FROM favorites WHERE user_id=? AND project_id=?",
                         (user["id"], pid)).fetchone()
        if ex:
            con.execute("DELETE FROM favorites WHERE user_id=? AND project_id=?",
                        (user["id"], pid))
            return {"favorited": False}
        con.execute("INSERT INTO favorites(user_id,project_id,created_at) VALUES(?,?,?)",
                    (user["id"], pid, db.now()))
        return {"favorited": True}


@app.get("/api/favorites")
def list_favorites(user: dict = Depends(auth.current_user)):
    with db.connect() as con:
        rows = con.execute(
            "SELECT p.id,p.name,p.bpm,p.time_sig,p.source,p.updated_at FROM favorites f "
            "JOIN projects p ON p.id=f.project_id WHERE f.user_id=? ORDER BY f.created_at DESC",
            (user["id"],),
        ).fetchall()
    return {"items": db.rows_to_dicts(rows)}


@app.get("/api/projects/{pid}/comments")
def list_comments(pid: str):
    with db.connect() as con:
        rows = con.execute(
            "SELECT c.id,c.body,c.created_at,u.display,u.username FROM comments c "
            "JOIN users u ON u.id=c.user_id WHERE c.project_id=? ORDER BY c.created_at",
            (pid,),
        ).fetchall()
    return {"items": db.rows_to_dicts(rows)}


@app.post("/api/projects/{pid}/comments")
def add_comment(pid: str, payload: dict, user: dict = Depends(auth.current_user)):
    body = (payload.get("body") or "").strip()
    if not body:
        raise _err(400, "评论不能为空")
    with db.connect() as con:
        p = con.execute("SELECT id FROM projects WHERE id=?", (pid,)).fetchone()
        if not p:
            raise _err(404, "工程不存在")
        con.execute("INSERT INTO comments(project_id,user_id,body,created_at) VALUES(?,?,?,?)",
                    (pid, user["id"], body[:2000], db.now()))
    return {"ok": True}


# ============================================================ 静态前端
WEB_DIR = BASE_DIR / "web" / "dist"
if WEB_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(WEB_DIR / "assets")), name="assets")

    @app.get("/")
    def index_page():
        return FileResponse(str(WEB_DIR / "index.html"))

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        if full_path.startswith("api/"):
            raise _err(404, "接口不存在")
        f = WEB_DIR / full_path
        if f.is_file():
            return FileResponse(str(f))
        return FileResponse(str(WEB_DIR / "index.html"))


def run():
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    run()
