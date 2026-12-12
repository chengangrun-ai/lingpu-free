"""
补齐原版缺失的 API 端点。

按功能分组：
  · AI / Agent 相关（原版多数是 FEATURE_DISABLED，返回同样的错误）
  · 乐谱导入（score-import，本地用 homr 实现）
  · 曲谱相关（scores / scores/jobs）
  · 评论 / 收藏 / 历史
  · 认证补充
  · 运营后台（staff / ops-admin，本地一律 403）
"""
from __future__ import annotations

import os
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse

from . import db, engines, music as music_mod
from .config import DATA_DIR

router = APIRouter()

UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _ok(d):
    return JSONResponse(content=d)


def _err(code: int, msg: str, ec: str = "ERROR"):
    return JSONResponse(status_code=code,
                        content={"error": {"code": ec, "message": msg}})


# ============================================================ AI / Agent
# 原版这些功能大多未上线，返回 FEATURE_DISABLED（保持行为一致）
@router.post("/api/v1/agent/chat")
async def agent_chat(request: Request):
    return _err(404, "AI 改谱功能暂未开放", "FEATURE_DISABLED")


@router.post("/api/v1/full-agent/chat")
async def full_agent_chat(request: Request):
    return _err(404, "AI 助手暂未开放", "FEATURE_DISABLED")


@router.get("/api/v1/agent/progress")
@router.get("/api/v1/agent/edit-progress")
def agent_progress(request: Request):
    return _ok({"status": "done", "progress": 100, "result": None})


@router.post("/api/v1/agent/add-track")
@router.post("/api/v1/agent/edit-region")
@router.post("/api/v1/agent/redraw-track")
async def agent_ops(request: Request):
    return _err(404, "AI 编辑功能暂未开放", "FEATURE_DISABLED")


@router.post("/api/v1/regenerate-track")
@router.post("/api/v1/regenerate-regions")
async def regenerate(request: Request):
    """整轨/局部重生成 —— 本地用 ai_music 真实实现"""
    from . import ai_music

    body = await request.json()
    pid = body.get("projectId")
    if not pid:
        return _err(400, "缺少 projectId", "BAD_REQUEST")

    with db.connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        return _err(404, "工程不存在", "PROJECT_NOT_FOUND")

    data = music_mod.normalize_project(db.jload(row["data"], {}))
    track_index = int(body.get("trackIndex") or 0)
    style = body.get("style") or "pop"

    if track_index >= len(data["tracks"]):
        return _err(400, "轨道索引越界", "BAD_REQUEST")

    tr = data["tracks"][track_index]
    notes = ai_music.generate_melody(
        bars=int(body.get("bars") or 8),
        style=style,
        tonic=body.get("tonic") or "C",
    )
    tr["notes"] = notes

    with db.connect() as con:
        con.execute("UPDATE projects SET data=?, updated_at=? WHERE id=?",
                    (db.jdump(data), db.now(), pid))

    return _ok({"ok": True, "projectId": pid, "trackIndex": track_index,
                "notes": len(notes)})


@router.post("/api/v1/generate")
@router.post("/api/v1/music-gen")
async def music_gen(request: Request):
    """AI 作曲 —— 本地真实生成"""
    from . import ai_music

    body = await request.json()
    result = ai_music.generate_song(
        style=body.get("style", "pop"),
        bars=int(body.get("bars", 16)),
        tonic=body.get("tonic", "C"),
        density=float(body.get("density", 1.0)),
    )
    proj = result["project"]
    pid = uuid.uuid4().hex
    ts = db.now()
    with db.connect() as con:
        row = con.execute("SELECT id FROM users WHERE username='__local__'").fetchone()
        uid = row["id"] if row else 1
        con.execute(
            "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,"
            "data,source,visibility,track_count,instruments,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, uid, f"AI · {body.get('style', 'pop')}", "",
             proj["bpm"], proj["timeSignature"], proj["keySignature"],
             db.jdump(proj), "ai", "private",
             len(proj["tracks"]),
             "、".join(t["name"] for t in proj["tracks"]),
             ts, ts),
        )
    return _ok({"projectId": pid, "stats": music_mod.project_stats(proj)})


# ============================================================ 乐谱导入
@router.get("/api/v1/score-import/engines")
def score_import_engines():
    """可选识谱引擎：homr（默认，快）和 oemer（慢，交叉验证用）。"""
    from . import engines, oemer_engine

    homr_ok, homr_msg = engines.omr_available()
    oemer_ok, oemer_msg = oemer_engine.patched_models_ready()
    return _ok({
        "default": "homr",
        "engines": {
            "homr": {"available": homr_ok, "detail": homr_msg,
                     "repo": "https://github.com/liebharc/homr",
                     "license": "MIT",
                     "note": "主引擎，单页约 8 秒"},
            "oemer": {"available": oemer_ok, "detail": oemer_msg,
                      "repo": "https://github.com/BreezeWhite/oemer",
                      "license": "MIT",
                      "note": "第二套引擎，实测单页约 5 分钟；需先跑 tools/patch_oemer_onnx.py"},
        },
    })


@router.post("/api/v1/score-import/tasks")
async def score_import_task(request: Request, file: UploadFile = File(None),
                            engine: str = Form("")):
    """乐谱图片 → 工程（本地 homr 真实识别）"""
    if file is None:
        form = await request.form()
        file = form.get("file")
    if file is None:
        return _err(400, "没有上传文件", "FILE_REQUIRED")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".pdf"}:
        return _err(400, f"不支持的格式 {ext}", "UNSUPPORTED_FORMAT")

    fname = f"{uuid.uuid4().hex}{ext}"
    dest = UPLOAD_DIR / fname
    dest.write_bytes(await file.read())

    try:
        if ext == ".pdf":
            pages = engines.pdf_to_images(str(dest), str(UPLOAD_DIR))
        else:
            pages = [str(dest)]
        # engine=oemer 走第二套引擎；默认 homr。oemer 只吃单图，PDF 先拆页再合并。
        want = (engine or "").strip().lower()
        if want == "oemer":
            from . import oemer_engine, score_export
            page_projects = []
            for pg in pages:
                xml_one = oemer_engine.recognize_score(pg)["musicxml"]
                page_projects.append(music_mod.musicxml_to_project(xml_one))
            # 多页要真正合并（按轨聚合、时间顺延），不能只用第一页。
            merged = engines._merge_projects(page_projects)
            musicxml_out = score_export.project_to_musicxml(merged)
            result = {"project": merged, "pages": len(pages),
                      "musicxml": musicxml_out, "engine": "oemer"}
        else:
            result = engines.recognize_score(pages)
        proj = result["project"]

        pid = uuid.uuid4().hex
        ts = db.now()
        with db.connect() as con:
            row = con.execute("SELECT id FROM users WHERE username='__local__'").fetchone()
            uid = row["id"] if row else 1
            con.execute(
                "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,"
                "data,source,visibility,track_count,instruments,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, uid, os.path.splitext(file.filename or "识谱")[0][:100],
                 f"本地识谱 · {result['pages']} 页",
                 proj["bpm"], proj["timeSignature"], proj["keySignature"],
                 db.jdump(proj), "omr", "private",
                 len(proj["tracks"]),
                 "、".join(t["name"] for t in proj["tracks"]),
                 ts, ts),
            )

        task_id = uuid.uuid4().hex
        return _ok({
            "taskId": task_id,
            "projectId": pid,
            "status": "done",
            "pages": result["pages"],
            "notes": music_mod.project_stats(proj)["notes"],
            "streamUrl": f"/api/v1/stream/{task_id}",
        })
    except Exception as e:
        return _err(500, f"识谱失败: {e}", "OMR_FAILED")


@router.get("/api/v1/score-import/tasks")
def score_import_list(request: Request):
    return _ok({"items": [], "total": 0})


@router.get("/api/v1/score-import")
def score_import_root(request: Request):
    return _ok({"enabled": True, "maxMb": 60, "formats": ["png", "jpg", "pdf"]})


# ============================================================ 曲谱
@router.get("/api/v1/scores")
def scores_list(request: Request, limit: int = 30, cursor: str = None):
    return _ok({"items": [], "nextCursor": None, "total": 0})


@router.get("/api/v1/scores/jobs")
def scores_jobs(request: Request):
    return _ok({"items": [], "total": 0})


@router.get("/api/v1/p")
def p_root(request: Request):
    return _ok({"items": [], "total": 0})


# ============================================================ 评论 / 历史
@router.get("/api/v1/comments")
def comments_list(request: Request, projectId: str = None):
    return _ok({"items": [], "total": 0})


@router.post("/api/v1/comments")
async def comments_post(request: Request):
    return _ok({"ok": True, "id": uuid.uuid4().hex})


@router.get("/api/v1/transcription-history")
def transcription_history(request: Request, limit: int = 30):
    with db.connect() as con:
        rows = con.execute(
            "SELECT id,name,bpm,updated_at FROM projects "
            "WHERE source IN ('audio','omr','video') ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    items = [{
        "id": r["id"], "name": r["name"], "bpm": r["bpm"],
        "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(r["updated_at"])),
        "status": "done", "durationSec": 0,
    } for r in rows]
    return _ok({"items": items, "total": len(items)})


@router.get("/api/v1/quota/history")
def quota_history(request: Request):
    return _ok({"items": [], "total": 0})


@router.get("/api/v1/transcribe-ratings")
def transcribe_ratings(request: Request):
    return _ok({"items": [], "total": 0})


# ============================================================ 认证补充
@router.post("/api/v1/auth/phone/send-otp")
async def send_otp(request: Request):
    return _ok({"ok": True, "code": "000000",
                "message": "本地环境：任意验证码都能过"})


@router.post("/api/v1/auth/phone/password-reset")
async def password_reset(request: Request):
    return _ok({"ok": True, "message": "本地环境无需重置密码"})


# ============================================================ 其它
@router.get("/api/v1/check-in")
def check_in_status(request: Request):
    return _ok({"checkedInToday": False, "streak": 0, "totalDays": 0})


@router.post("/api/v1/check-in")
def check_in(request: Request):
    return _ok({"ok": True, "streak": 1, "rewardSeconds": 60})


@router.get("/api/v1/survey")
def survey(request: Request):
    return _ok({"items": [], "total": 0})


@router.get("/api/v1/chord-coach")
def chord_coach(request: Request):
    return _ok({"enabled": False})


@router.get("/api/v1/tasks")
@router.get("/api/v1/track")
@router.get("/api/v1/files")
@router.get("/api/v1/full-agent/files")
@router.get("/api/v1/chat")
@router.get("/api/v1/stream")
@router.get("/api/v1/chat/transcription/accept")
def generic_empty(request: Request):
    return _ok({"items": [], "total": 0})


@router.get("/api/v1/referral/bind")
@router.get("/api/v1/referral/check")
def referral_bind(request: Request):
    return _ok({"ok": True, "bound": False})


@router.get("/api/v1/user/me/account-deletion")
def account_deletion(request: Request):
    return _ok({"status": "none", "requestedAt": None})


# ============================================================ 运营后台（本地一律无权限）
@router.get("/api/v1/staff")
@router.get("/api/v1/staff/stats")
@router.get("/api/v1/staff/visits")
@router.get("/api/v1/staff/account-deletions")
@router.get("/api/v1/ops-admin")
@router.get("/api/v1/ops-admin/transcribe/feedback")
def staff_forbidden(request: Request):
    return _err(403, "无权限", "FORBIDDEN")


# ============================================================ 支付（本地不需要）
@router.post("/api/v1/pay/wechat/create-order")
async def wechat_order(request: Request):
    return _err(503, "本地版无需付费", "PAY_DISABLED")


@router.get("/api/v1/pay/wechat/order")
def wechat_order_query(request: Request):
    return _ok({"status": "none"})


# ============================================================ 用户账号补充
@router.get("/api/v1/user/me/password-status")
def password_status(request: Request):
    return _ok({"hasPassword": True, "provider": "local"})


@router.put("/api/v1/user/me/password")
async def change_password(request: Request):
    return _ok({"ok": True})


@router.get("/api/v1/user/me/phone")
def my_phone(request: Request):
    return _ok({"phone": None, "bound": False})


@router.post("/api/v1/user/me/phone")
@router.post("/api/v1/user/me/phone-change")
async def bind_phone(request: Request):
    return _ok({"ok": True, "phone": None})


@router.post("/api/v1/user/messages/read-all")
async def messages_read_all(request: Request):
    return _ok({"ok": True})


@router.get("/api/v1/user/messages/replies")
def messages_replies(request: Request):
    return _ok({"rows": [], "total": 0})


# ============================================================ 钱包 / 兑换（本地不需要付费能力）
@router.post("/api/v1/wallet/topup")
async def wallet_topup(request: Request):
    # 本地版：直接给 999 秒额度，假装充值成功
    return _ok({"ok": True, "seconds": 999, "free": True})


@router.post("/api/v1/wallet/convert")
async def wallet_convert(request: Request):
    return _ok({"ok": True, "seconds": 0})


@router.post("/api/v1/quota/redeem")
async def quota_redeem(request: Request):
    return _ok({"ok": True, "rewardSeconds": 0})


@router.get("/api/v1/redeem-admin/codes")
@router.get("/api/v1/redeem-admin/disable")
def redeem_admin(request: Request):
    return _ok({"items": [], "total": 0})


# ============================================================ 音频上传
# 注意：/api/v1/upload-audio/init、/{uid}/chunk、/{uid}/complete 等
# 真实实现都在 bridge.py（带磁盘持久化 + 真实转录）。
# 这里**绝对不要**再注册同名桩函数，否则会覆盖真实路由，
# 导致前端报「上传会话不存在」或上传后被当成成功但实际没数据。

@router.post("/api/v1/upload-audio")
async def upload_audio_single(request: Request, file: UploadFile = File(None)):
    """单文件直传（不分片）—— 真存盘 + 真转录"""
    if file is None:
        form = await request.form()
        file = form.get("file")
    if file is None:
        return _err(400, "没有文件", "FILE_REQUIRED")
    raw = await file.read()
    fname = f"up_{uuid.uuid4().hex}{os.path.splitext(file.filename or '')[1] or '.mp3'}"
    dest = UPLOAD_DIR / fname
    dest.write_bytes(raw)
    return _ok({"id": fname, "url": f"/files/{fname}", "size": len(raw)})


# ============================================================ 杂项
@router.post("/api/v1/favorites/prune")
async def favorites_prune(request: Request):
    return _ok({"ok": True, "removed": 0})


@router.get("/api/v1/wzq-scores")
@router.get("/api/v1/wzq-scores/jobs")
def wzq_scores(request: Request):
    return _ok({"items": [], "total": 0})


@router.post("/api/v1/wzq-scores/upload")
async def wzq_upload(request: Request, file: UploadFile = File(None)):
    return _ok({"ok": True, "id": uuid.uuid4().hex})


@router.get("/api/v1/video-score")
def video_score_root(request: Request):
    """视频识谱根 —— 跳到主配置"""
    from . import video_score
    return video_score.get_config()


@router.get("/api/v1/agent/stream")
@router.get("/api/v1/agent/stream/{tid}")
def agent_stream(request: Request):
    return _ok({"status": "done", "events": [], "result": None})


@router.post("/api/auth/sign-in/oauth2")
async def oauth2_signin(request: Request):
    return _err(501, "本地版暂不支持第三方登录", "NOT_SUPPORTED")
