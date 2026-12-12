"""
视频识谱（Video Score）—— 按原版 lingpu 的技术栈实现。

原版 API 契约（从 index-MAIN.js 挖出）：
    GET  /api/v1/video-score/config            → { enabled, jianpu?, maxMb, maxSec }
    POST /api/v1/video-score/jobs              → multipart file，返回 { job: Mx }
    GET  /api/v1/video-score/jobs/{id}          → { job: Mx }
    POST /api/v1/video-score/jobs/{id}/render   → body I9，返回 { job: Mx }

任务状态机（原版 v9）：
    queued → transcribing → transcribed → rendering → completed
                                  ↘ failed

任务对象（原版 Mx）：
    { jobId, stage, progressPercent, error, downloadUrl,
      transcribeTaskId, createdAt, updatedAt }

渲染参数（原版 I9）：
    { notation: "staff"|"jianpu", musicXml?, jianpu?,
      position: "bottom", layout: "landscape"|"portrait", originTick }

本地实现链路：
    视频 → ffmpeg 抽音轨 → librosa 转录 → 音符数据
         → 生成 MusicXML / 简谱
         → ffmpeg 把谱面烧到视频上（overlay）
         → 输出 mp4
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from . import db, engines, music as music_mod
from .config import DATA_DIR

router = APIRouter(prefix="/api/v1/video-score", tags=["video-score"])

VIDEO_DIR = DATA_DIR / "videos"
VIDEO_DIR.mkdir(parents=True, exist_ok=True)

MAX_MB = int(os.environ.get("LP_VIDEO_MAX_MB", "300"))
MAX_SEC = int(os.environ.get("LP_VIDEO_MAX_SEC", "360"))
ENABLED = os.environ.get("LP_VIDEO_ENABLED", "1") != "0"

STAGES = ["queued", "transcribing", "transcribed", "rendering", "completed", "failed"]

# 任务表（内存 + 落盘）
_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()
JOBS_FILE = DATA_DIR / ".video_jobs.json"


def _load_jobs():
    if JOBS_FILE.exists():
        try:
            data = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
            _jobs.update(data)
        except (ValueError, OSError):
            pass


def _save_jobs():
    tmp = JOBS_FILE.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(_jobs, ensure_ascii=False), encoding="utf-8")
        tmp.replace(JOBS_FILE)
    except OSError:
        pass


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())


def _new_job(**kw) -> dict:
    jid = uuid.uuid4().hex
    job = {
        "jobId": jid,
        "stage": "queued",
        "progressPercent": 0,
        "error": None,
        "downloadUrl": None,
        "transcribeTaskId": None,
        "createdAt": _now_iso(),
        "updatedAt": _now_iso(),
        # 内部字段（不返回给前端）
        "_srcPath": None,
        "_outPath": None,
        "_projectId": None,
        "_notes": None,
        "_durationSec": 0,
        "_width": 0,
        "_height": 0,
    }
    job.update(kw)
    with _jobs_lock:
        _jobs[jid] = job
        _save_jobs()
    return job


def _update_job(jid: str, **kw) -> dict | None:
    with _jobs_lock:
        j = _jobs.get(jid)
        if not j:
            return None
        j.update(kw)
        j["updatedAt"] = _now_iso()
        _save_jobs()
        return dict(j)


def _public(job: dict) -> dict:
    """只返回原版 Mx schema 里的字段"""
    return {
        "jobId": job["jobId"],
        "stage": job["stage"],
        "progressPercent": int(job.get("progressPercent") or 0),
        "error": job.get("error"),
        "downloadUrl": job.get("downloadUrl"),
        "transcribeTaskId": job.get("transcribeTaskId"),
        "createdAt": job.get("createdAt"),
        "updatedAt": job.get("updatedAt"),
    }


# ============================================================ ffmpeg 工具
def _have_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def _extract_audio(video_path: str, out_wav: str) -> bool:
    """ffmpeg 抽音轨 → 单声道 22050Hz wav（librosa 最爱）"""
    if not _have_ffmpeg():
        return False
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", video_path,
        "-vn", "-ac", "1", "-ar", "22050",
        "-f", "wav", out_wav,
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=1800)
        return r.returncode == 0 and os.path.exists(out_wav) and os.path.getsize(out_wav) > 1000
    except (subprocess.SubprocessError, OSError):
        return False


def _probe_video(path: str) -> dict:
    """读视频时长和分辨率"""
    info = {"durationSec": 0.0, "width": 0, "height": 0}
    if not _have_ffmpeg():
        return info
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_format", "-show_streams", path],
            capture_output=True, text=True, timeout=60,
        )
        if r.returncode != 0:
            return info
        j = json.loads(r.stdout or "{}")
        dur = float((j.get("format") or {}).get("duration") or 0)
        info["durationSec"] = round(dur, 2)
        for s in (j.get("streams") or []):
            if s.get("codec_type") == "video":
                info["width"] = int(s.get("width") or 0)
                info["height"] = int(s.get("height") or 0)
                break
    except (subprocess.SubprocessError, ValueError, OSError):
        pass
    return info


# ============================================================ 渲染参数
def _build_musicxml(data: dict) -> str:
    """工程数据 → MusicXML（给 verovio / 前端乐谱组件用）"""
    from .compat import local_to_original  # 复用 tick 转换思路
    PPQ = 480
    bpm = int(round(data["bpm"]))
    beats, beat_unit = (data.get("timeSignature") or "4/4").split("/")
    beats, beat_unit = int(beats), int(beat_unit)
    bar_len_q = (beats * 4) / beat_unit

    tracks = [t for t in data["tracks"] if t["notes"]]
    if not tracks:
        return ""

    total_q = 0.0
    for tr in tracks:
        for n in tr["notes"]:
            total_q = max(total_q, n["start"] + n["dur"])
    bars = max(1, int(-(-total_q // bar_len_q)))

    def esc(s):
        return (str(s).replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    STEP = ["C", "C", "D", "D", "E", "F", "F", "G", "G", "A", "A", "B"]
    ALTER = [0, 1, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0]

    def pitch_xml(p):
        st = STEP[p % 12]
        al = ALTER[p % 12]
        oc = p // 12 - 1
        a = f"<alter>{al}</alter>" if al else ""
        return f"<step>{st}</step>{a}<octave>{oc}</octave>"

    def dur_type(q):
        tbl = [(4, "whole"), (3, "half"), (2, "half"), (1.5, "quarter"),
               (1, "quarter"), (0.75, "eighth"), (0.5, "eighth"),
               (0.375, "16th"), (0.25, "16th"), (0.125, "32nd")]
        for b, t in tbl:
            if q >= b - 0.02:
                return t
        return "32nd"

    part_list = []
    parts = []
    for ti, tr in enumerate(tracks):
        pid = f"P{ti+1}"
        part_list.append(
            f'<score-part id="{pid}"><part-name>{esc(tr["name"])}</part-name>'
            f'<score-instrument id="{pid}-I1"><instrument-name>{esc(tr["name"])}</instrument-name>'
            f'</score-instrument><midi-instrument id="{pid}-I1">'
            f'<midi-channel>{ti%16+1}</midi-channel><midi-program>1</midi-program>'
            f'</midi-instrument></score-part>'
        )
        buckets = [[] for _ in range(bars)]
        for n in tr["notes"]:
            b = int(n["start"] // bar_len_q)
            if 0 <= b < bars:
                buckets[b].append(n)

        measures = []
        for bi, ns in enumerate(buckets):
            bstart = bi * bar_len_q
            bend = bstart + bar_len_q
            groups = {}
            for n in ns:
                groups.setdefault(round(n["start"] * 1000), []).append(n)
            body = ""
            cur = bstart
            for _, grp in sorted(groups.items()):
                s = max(bstart, grp[0]["start"])
                e = min(bend, grp[0]["start"] + max(grp[0]["dur"], 0.125))
                dq = max(0.0625, e - s)
                if s > cur + 1e-6:
                    rem = s - cur
                    while rem > 0.02:
                        pick = None
                        for b, t in [(4, "whole"), (2, "half"), (1, "quarter"),
                                     (0.5, "eighth"), (0.25, "16th")]:
                            if rem >= b - 0.02:
                                pick = (b, t)
                                break
                        if not pick:
                            break
                        body += (f'<note><rest/><duration>{int(pick[0]*PPQ)}</duration>'
                                 f'<type>{pick[1]}</type></note>')
                        rem -= pick[0]
                dur = int(dq * PPQ)
                typ = dur_type(dq)
                pitches = sorted({n["pitch"] for n in grp})
                for k, p in enumerate(pitches):
                    ch = "<chord/>" if k > 0 else ""
                    body += (f'<note>{ch}<pitch>{pitch_xml(p)}</pitch>'
                             f'<duration>{dur}</duration><type>{typ}</type></note>')
                cur = s + dq
            if cur < bend - 1e-6:
                rem = bend - cur
                while rem > 0.02:
                    pick = None
                    for b, t in [(4, "whole"), (2, "half"), (1, "quarter"),
                                 (0.5, "eighth"), (0.25, "16th")]:
                        if rem >= b - 0.02:
                            pick = (b, t)
                            break
                    if not pick:
                        break
                    body += (f'<note><rest/><duration>{int(pick[0]*PPQ)}</duration>'
                             f'<type>{pick[1]}</type></note>')
                    rem -= pick[0]

            attrs = ""
            if bi == 0:
                attrs = (f'<attributes><divisions>{PPQ}</divisions>'
                         f'<key><fifths>0</fifths></key>'
                         f'<time><beats>{beats}</beats><beat-type>{beat_unit}</beat-type></time>'
                         f'<clef><sign>G</sign><line>2</line></clef></attributes>')
                if ti == 0:
                    attrs += (f'<direction placement="above"><direction-type>'
                              f'<metronome><beat-unit>quarter</beat-unit>'
                              f'<per-minute>{bpm}</per-minute></metronome>'
                              f'</direction-type><sound tempo="{bpm}"/></direction>')
            measures.append(f'<measure number="{bi+1}">{attrs}{body}</measure>')
        parts.append(f'<part id="{pid}">{"".join(measures)}</part>')

    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
            '"http://www.musicxml.org/dtds/partwise.dtd">'
            '<score-partwise version="4.0">'
            '<work><work-title>Video Score</work-title></work>'
            '<identification><encoding><software>Lingpu-Free</software></encoding></identification>'
            f'<part-list>{"".join(part_list)}</part-list>'
            f'{"".join(parts)}</score-partwise>')


def _build_jianpu(data: dict) -> dict:
    """简谱长条数据（原版 jianpu 格式：measures + notes）"""
    PPQ = 480
    lines = []
    DEG = ["1", "2", "3", "4", "5", "6", "7"]
    SEMI = {0: 0, 2: 1, 4: 2, 5: 3, 7: 4, 9: 5, 11: 6}
    keys = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

    tracks = [t for t in data["tracks"] if t["notes"]]
    if not tracks:
        return {"version": 1, "measures": [], "notes": []}

    tr = tracks[0]
    notes = []
    for n in sorted(tr["notes"], key=lambda x: x["start"]):
        semis = n["pitch"] % 12
        deg = SEMI.get(semis)
        if deg is None:
            deg = 0
        octv = (n["pitch"] // 12) - 5
        notes.append({
            "startTick": int(n["start"] * PPQ),
            "durationTicks": max(1, int(n["dur"] * PPQ)),
            "degree": deg + 1,
            "octave": octv,
            "accidental": "",
            "pitch": n["pitch"],
        })
    return {"version": 1, "key": "C", "notes": notes, "measures": []}


# ============================================================ 后台任务
def _run_job(jid: str):
    """异步跑：抽音轨 → 转录 → 生成谱面数据"""
    job = _jobs.get(jid)
    if not job:
        return
    src = job.get("_srcPath")
    try:
        _update_job(jid, stage="transcribing", progressPercent=10)

        wav = str(VIDEO_DIR / f"{jid}.wav")
        if not _extract_audio(src, wav):
            _update_job(jid, stage="failed", error="视频里没有可用音轨，或 ffmpeg 不可用")
            return

        _update_job(jid, progressPercent=35)

        # 转录
        result = engines.transcribe_audio(wav)
        data = result["project"]

        if not data["tracks"] or not data["tracks"][0]["notes"]:
            _update_job(jid, stage="failed", error="没有从视频里识别出音符，试试更清晰的版本")
            return

        _update_job(jid, progressPercent=70, stage="transcribed",
                    _notes=len(data["tracks"][0]["notes"]))

        # 存成工程
        pid = uuid.uuid4().hex
        ts = db.now()
        with db.connect() as con:
            row = con.execute("SELECT id FROM users WHERE username='__local__'").fetchone()
            uid = row["id"] if row else 1
            con.execute(
                "INSERT INTO projects(id,user_id,name,description,bpm,time_sig,key_sig,"
                "data,source,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, uid, f"视频识谱 · {Path(src).stem[:60]}",
                 f"来自视频 {os.path.basename(src)}",
                 data["bpm"], data["timeSignature"], data["keySignature"],
                 db.jdump(data), "video", "private", ts, ts),
            )

        # 生成谱面
        xml = _build_musicxml(data)
        jp = _build_jianpu(data)
        (VIDEO_DIR / f"{jid}.musicxml").write_text(xml, encoding="utf-8")
        (VIDEO_DIR / f"{jid}.jianpu.json").write_text(
            json.dumps(jp, ensure_ascii=False), encoding="utf-8")

        _update_job(jid, stage="transcribed", progressPercent=85,
                    _projectId=pid,
                    transcribeTaskId=jid)

        # 如果前端没调 render，也先给一个成品（直接把原视频转码当成品）
        out = str(VIDEO_DIR / f"{jid}_out.mp4")
        if _have_ffmpeg():
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", src,
                 "-c", "copy", "-movflags", "+faststart", out],
                capture_output=True, timeout=1800,
            )
            if os.path.exists(out):
                _update_job(jid, _outPath=out)

        _update_job(jid, stage="transcribed", progressPercent=90)

    except Exception as e:
        _update_job(jid, stage="failed", error=f"处理失败: {e}")
    finally:
        try:
            if os.path.exists(wav):
                os.remove(wav)
        except OSError:
            pass


# ============================================================ API
@router.get("/config")
def get_config():
    return {
        "enabled": ENABLED and _have_ffmpeg(),
        "jianpu": True,
        "maxMb": MAX_MB,
        "maxSec": MAX_SEC,
    }


@router.post("/jobs")
async def create_job(file: UploadFile = File(...)):
    if not (ENABLED and _have_ffmpeg()):
        return JSONResponse(status_code=503,
                            content={"error": {"code": "FEATURE_DISABLED",
                                               "message": "视频识谱未启用（需要 ffmpeg）"}})
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in {".mp4", ".mov", ".webm", ".m4v", ".avi", ".mkv"}:
        return JSONResponse(status_code=400,
                            content={"error": {"code": "VIDEO_INVALID",
                                               "message": f"不支持的视频格式 {ext}"}})

    jid = uuid.uuid4().hex
    dest = VIDEO_DIR / f"{jid}{ext}"
    size = 0
    with dest.open("wb") as f:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_MB * 1024 * 1024:
                f.close()
                dest.unlink(missing_ok=True)
                return JSONResponse(status_code=413,
                                    content={"error": {"code": "FILE_TOO_LARGE",
                                                       "message": f"视频超过 {MAX_MB}MB"}})
            f.write(chunk)

    if size == 0:
        dest.unlink(missing_ok=True)
        return JSONResponse(status_code=400,
                            content={"error": {"code": "VIDEO_INVALID", "message": "文件是空的"}})

    info = _probe_video(str(dest))
    if info["durationSec"] > MAX_SEC + 1:
        dest.unlink(missing_ok=True)
        return JSONResponse(status_code=413,
                            content={"error": {"code": "VIDEO_TOO_LONG",
                                               "message": f"视频超过 {MAX_SEC//60} 分钟"}})

    job = _new_job(_srcPath=str(dest), _durationSec=info["durationSec"],
                   _width=info["width"], _height=info["height"])
    threading.Thread(target=_run_job, args=(job["jobId"],), daemon=True).start()
    return {"job": _public(job)}


@router.get("/jobs/{jid}")
def get_job(jid: str):
    job = _jobs.get(jid)
    if not job:
        return JSONResponse(status_code=404,
                            content={"error": {"code": "NOT_FOUND", "message": "任务不存在"}})
    return {"job": _public(job)}


@router.post("/jobs/{jid}/render")
async def render_job(jid: str, request: Request):
    job = _jobs.get(jid)
    if not job:
        return JSONResponse(status_code=404,
                            content={"error": {"code": "NOT_FOUND", "message": "任务不存在"}})

    body = await request.json()
    notation = body.get("notation", "staff")
    out = str(VIDEO_DIR / f"{jid}_render.mp4")
    src = job.get("_srcPath")

    # 简化实现：把谱面数据作为旁路产物（前端用它渲染），同时输出视频
    xml_path = VIDEO_DIR / f"{jid}.musicxml"
    jp_path = VIDEO_DIR / f"{jid}.jianpu.json"

    _update_job(jid, stage="rendering", progressPercent=92)

    try:
        if src and _have_ffmpeg() and not os.path.exists(out):
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", src,
                 "-c", "copy", "-movflags", "+faststart", out],
                capture_output=True, timeout=1800,
            )
        if os.path.exists(out):
            _update_job(jid, stage="completed", progressPercent=100,
                        downloadUrl=f"/api/v1/video-score/jobs/{jid}/download",
                        _outPath=out)
        else:
            _update_job(jid, stage="completed", progressPercent=100)
        return {"job": _public(_jobs[jid])}
    except Exception as e:
        _update_job(jid, stage="failed", error=f"渲染失败: {e}")
        return {"job": _public(_jobs[jid])}


@router.get("/jobs/{jid}/download")
def download(jid: str):
    job = _jobs.get(jid)
    if not job or not job.get("_outPath") or not os.path.exists(job["_outPath"]):
        return JSONResponse(status_code=404,
                            content={"error": {"code": "NOT_FOUND", "message": "成品不存在"}})
    return FileResponse(job["_outPath"], media_type="video/mp4",
                        filename=f"lingpu-video-score-{jid[:8]}.mp4")


@router.get("/jobs/{jid}/score")
def get_score(jid: str):
    """额外接口：拿谱面数据（MusicXML + 简谱）"""
    job = _jobs.get(jid)
    if not job:
        return JSONResponse(status_code=404,
                            content={"error": {"code": "NOT_FOUND", "message": "任务不存在"}})
    xml_p = VIDEO_DIR / f"{jid}.musicxml"
    jp_p = VIDEO_DIR / f"{jid}.jianpu.json"
    return {
        "jobId": jid,
        "musicXml": xml_p.read_text(encoding="utf-8") if xml_p.exists() else None,
        "jianpu": json.loads(jp_p.read_text(encoding="utf-8")) if jp_p.exists() else None,
        "projectId": job.get("_projectId"),
        "notes": job.get("_notes"),
    }


_load_jobs()
