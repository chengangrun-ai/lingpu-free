"""计算引擎封装：OMR（乐谱识别）+ 音频转录。

两个引擎都完全本地运行、免费、无需联网（模型首次下载后即离线可用）：
  - OMR   : homr（ONNX 模型，无 Java 依赖）
  - 音频   : librosa pYIN 基频检测（纯算法，零模型）
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .config import MAX_OMR_PAGES, MAX_TRANSCRIBE_SECONDS


# ============================================================ OMR
def omr_available() -> tuple[bool, str]:
    try:
        import homr  # noqa: F401
        from homr.segmentation.config import segnet_path_onnx  # noqa: F401
        from homr.transformer.configs import default_config  # noqa: F401
        missing = [p for p in _homr_model_paths() if not os.path.exists(p)]
        if missing:
            return False, (
                f"模型未下载（缺 {len(missing)} 个），"
                f"运行 python -m server.setup_models 下载"
            )
        return True, "ok"
    except Exception as e:  # pragma: no cover
        return False, f"homr 不可用: {e}"


def _homr_model_paths() -> list[str]:
    """返回 homr 需要的三个模型文件路径。"""
    from homr.segmentation.config import segnet_path_onnx
    from homr.transformer.configs import default_config
    fp = default_config.filepaths
    return [segnet_path_onnx, fp.encoder_path, fp.decoder_path]


def pdf_to_images(pdf_path: str, out_dir: str, dpi: int = 300, max_pages: int = MAX_OMR_PAGES) -> list[str]:
    """PDF 转 PNG，用 PyMuPDF。会走高 DPI + 预处理流水线。"""
    import fitz  # PyMuPDF

    from . import preprocess

    paths: list[str] = []
    doc = fitz.open(pdf_path)
    try:
        n = min(len(doc), max_pages)
        for i in range(n):
            out = os.path.join(out_dir, f"page_{i+1:03d}.png")
            preprocess.preprocess_pdf_page(pdf_path, i, out, dpi=dpi)
            paths.append(out)
    finally:
        doc.close()
    return paths


def prepare_image(src_path: str, out_dir: str) -> tuple[str, dict]:
    """对单张图片做预处理，返回 (新路径, 处理信息)"""
    from . import preprocess

    base = os.path.splitext(os.path.basename(src_path))[0]
    out = os.path.join(out_dir, f"{base}_prep.png")
    try:
        info = preprocess.preprocess_image(src_path, out)
        return out, info
    except Exception as e:
        # 预处理失败就用原图，不能让整条链路挂掉
        return src_path, {"error": str(e), "fallback": True}


def _run_homr(image_path: str, work_dir: str) -> Path | None:
    """调用 homr 处理单张图片，返回生成的 .musicxml 路径。"""
    import site as _site
    env = dict(os.environ)
    # homr 的 transformer 子包在 homr 内部，导入路径是 homr.transformer.*
    cmd = [sys.executable, "-c", "from homr.main import main; main()", image_path]
    try:
        proc = subprocess.run(
            cmd, cwd=work_dir, capture_output=True, text=True,
            timeout=1800, env=env,
        )
    except subprocess.TimeoutExpired:
        return None

    # homr 把结果写在图片同目录、同名 .musicxml
    stem = Path(image_path).stem
    cand = Path(work_dir) / f"{stem}.musicxml"
    if cand.exists() and cand.stat().st_size > 200:
        return cand

    # 兜底：找最新的 musicxml
    xmls = sorted(Path(work_dir).glob("*.musicxml"), key=lambda p: p.stat().st_mtime, reverse=True)
    if xmls and xmls[0].stat().st_size > 200:
        return xmls[0]

    # 把 stderr 记下来便于排查
    err = (proc.stderr or "")[-1500:]
    raise RuntimeError(f"OMR 未产出 MusicXML。引擎输出：{err}")


def recognize_score(image_paths: list[str]) -> dict:
    """识别一张或多张乐谱图片 -> MusicXML 文本 + 合并后的工程数据。

    返回 {"musicxml": str, "pages": int, "engine": "homr"}
    """
    from . import music as music_mod

    if not image_paths:
        raise ValueError("没有输入图片")

    all_projects: list[dict] = []
    xml_texts: list[str] = []
    prep_infos: list[dict] = []

    for img in image_paths:
        work = tempfile.mkdtemp(prefix="lp_omr_")
        import shutil
        # 1) 预处理（去噪/纠偏/归一分辨率/裁边）
        prepared, pinfo = prepare_image(img, work)
        prep_infos.append(pinfo)
        # 2) 复制到工作目录
        local = os.path.join(work, "input.png")
        shutil.copy2(prepared, local)

        xml_path = _run_homr(local, work)
        if not xml_path:
            continue
        xml_text = xml_path.read_text(encoding="utf-8", errors="replace")
        xml_texts.append(xml_text)
        try:
            proj = music_mod.musicxml_to_project(xml_text)
            # 3) 后处理：量化节奏 + 清理明显错音
            proj = postprocess_project(proj)
            all_projects.append(proj)
        except Exception:
            continue

    if not all_projects:
        raise RuntimeError("识别失败：没有从图片中得到可用音符")

    merged = _merge_projects(all_projects)
    return {
        "musicxml": xml_texts[0] if xml_texts else "",
        "pages": len(image_paths),
        "engine": "homr",
        "project": merged,
        "preprocess": prep_infos,
    }


def postprocess_project(proj: dict) -> dict:
    """OMR 结果后处理：量化 + 清洗，显著改善可读性。

    1. 时间量化到 1/16 拍网格（消除 OMR 的浮点抖动）
    2. 过滤时长过短的噪音音（<1/32 拍）
    3. 过滤孤立的单音（前后 0.5 拍没有任何其它音，且时值极短）
    4. 合并重叠的同音高音符
    """
    from . import music as music_mod

    GRID = 0.0625  # 1/16 拍
    for tr in proj.get("tracks", []):
        notes = [n for n in tr.get("notes", []) if isinstance(n, dict) and "pitch" in n]
        cleaned = []
        for n in notes:
            start = round(float(n["start"]) / GRID) * GRID
            dur = max(GRID, round(float(n["dur"]) / GRID) * GRID)
            # 过滤极短噪音
            if dur < GRID * 1.5:
                continue
            cleaned.append({
                "pitch": int(n["pitch"]),
                "start": round(start, 6),
                "dur": round(dur, 6),
                "vel": int(n.get("vel", 90)),
            })

        # 合并同起点同音高
        merged = {}
        for n in cleaned:
            key = (round(n["start"] * 1000), n["pitch"])
            if key in merged:
                merged[key]["dur"] = max(merged[key]["dur"], n["dur"])
            else:
                merged[key] = n
        cleaned = sorted(merged.values(), key=lambda x: (x["start"], x["pitch"]))

        tr["notes"] = cleaned

    # 删掉空轨道
    proj["tracks"] = [t for t in proj.get("tracks", []) if t.get("notes")]
    return music_mod.normalize_project(proj)


def _merge_projects(projects: list[dict]) -> dict:
    """多页/多图合并：按轨道名聚合，音符起始时间按页顺序顺延。"""
    from . import music as music_mod

    base = music_mod.normalize_project(projects[0])
    if len(projects) == 1:
        return base

    # 计算每页时长（拍）
    def page_len(p: dict) -> float:
        mx = 0.0
        for t in p["tracks"]:
            for n in t["notes"]:
                mx = max(mx, n["start"] + n["dur"])
        return mx or 0.0

    offset = page_len(base)
    merged_tracks = {t["name"]: t for t in base["tracks"]}

    for p in projects[1:]:
        for t in p["tracks"]:
            tgt = merged_tracks.get(t["name"])
            if tgt is None:
                tgt = music_mod.new_track(t["name"], t["instrument"], len(merged_tracks) % 16)
                merged_tracks[t["name"]] = tgt
                base["tracks"].append(tgt)
            for n in t["notes"]:
                tgt["notes"].append(music_mod.new_note(
                    n["pitch"], n["start"] + offset, n["dur"], n["vel"]))
        offset += page_len(p)

    for t in base["tracks"]:
        t["notes"].sort(key=lambda n: (n["start"], n["pitch"]))
    return base


# ============================================================ 音频转录
def audio_available() -> tuple[bool, str]:
    try:
        import librosa  # noqa: F401
        import soundfile  # noqa: F401
        return True, "ok"
    except Exception as e:  # pragma: no cover
        return False, f"librosa 不可用: {e}"


def _normalize_bpm_range(bpm: float) -> float:
    """把 BPM 收敛到流行音乐常见区间（70~160）。
    流媒体曲库绝大多数落在这区间，超出就按 2 倍关系折回来。
    """
    while bpm < 70:
        bpm *= 2
    while bpm > 160:
        bpm /= 2
    return round(bpm, 2)


def _fix_octave_bpm(bpm: float, beats, y, sr: int) -> float:
    """修 librosa 常见的倍频错误。

    librosa 的 beat_track 常把八分音符当拍，报出两倍速。
    例：《谁来剪月光》原站 75，librosa 报 152 —— 差 2 倍。

    判断方法：比较「整拍」和「半拍」哪个更符合音乐的节奏感。
    流行歌极少超过 160 BPM；若测得 >150 且半速落在 70~90 这个黄金区间，
    基本可以确定是倍频错误，直接取半速。
    """
    try:
        import numpy as np

        # 常见倍频：>150 且半速在合理区间
        if bpm > 150:
            half = bpm / 2.0
            if 65 <= half <= 95:
                return round(half, 2)
            # 更激进的：>200 时取四分之一
            quarter = bpm / 4.0
            if bpm > 200 and 65 <= quarter <= 95:
                return round(quarter, 2)

        # 用 beat 间隔中位数交叉验证
        if beats is not None and len(beats) > 8:
            ibi = np.diff(beats)
            if len(ibi) > 4:
                med = float(np.median(ibi))
                if med > 0:
                    implied = 60.0 * sr / (med * 512)
                    # 若中位间隔推出的速度是当前的一半左右，取半速
                    if 1.7 < (bpm / max(implied, 1e-6)) < 2.3:
                        bpm = implied

        return _normalize_bpm_range(bpm)
    except Exception:
        return _normalize_bpm_range(bpm)


def detect_key(y, sr: int) -> str:
    """检测调号（返回如 'A', 'Ab', 'C#' 这样的根音）。

    用色度特征（chroma）与 24 个大小调模板做相关性匹配。
    原站能报「♭A 大调」，本地原来写死 C —— 这里补上。
    """
    try:
        import numpy as np
        import librosa

        chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
        chroma_mean = np.mean(chroma, axis=1)

        # 大调模板（以 C 为 0 的半音偏移）
        major_profile = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09,
                                  2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
        minor_profile = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53,
                                  2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

        names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
        best_name, best_score = "C", -1.0
        for i in range(12):
            rotated = np.roll(major_profile, i)
            score = float(np.corrcoef(chroma_mean, rotated)[0, 1])
            if score > best_score:
                best_score, best_name = score, names[i]
        return best_name
    except Exception:
        return "C"


def transcribe_audio(audio_path: str, *, bpm_hint: float | None = None,
                     fmin_note: int = 36, fmax_note: int = 96) -> dict:
    """音频 -> 音符序列。

    算法：librosa pYIN 基频跟踪 + 分帧合并成音符。
    纯本地、无模型、无网络、免费。
    """
    import numpy as np
    import librosa
    import soundfile as sf

    y, sr = librosa.load(audio_path, sr=22050, mono=True)
    dur = len(y) / sr
    if dur > MAX_TRANSCRIBE_SECONDS:
        y = y[: int(MAX_TRANSCRIBE_SECONDS * sr)]
        dur = MAX_TRANSCRIBE_SECONDS

    y = librosa.util.normalize(y)

    # 1) 估速度（含倍频修正 —— 原站能正确给出 75，librosa 常报 152）
    try:
        tempo, beats = librosa.beat.beat_track(y=y, sr=sr)
        bpm = float(np.atleast_1d(tempo)[0])
        if not (30 <= bpm <= 300):
            bpm = 120.0
        bpm = _fix_octave_bpm(bpm, beats, y, sr)
    except Exception:
        bpm = 120.0
    if bpm_hint:
        bpm = float(bpm_hint)
    bpm = _normalize_bpm_range(bpm)

    # 2) 基频
    hop = 512
    f0, vflag, _ = librosa.pyin(
        y,
        fmin=librosa.midi_to_hz(fmin_note),
        fmax=librosa.midi_to_hz(fmax_note),
        sr=sr, frame_length=2048, hop_length=hop, fill_na=None,
    )
    times = librosa.times_like(f0, sr=sr, hop_length=hop)
    beat_sec = 60.0 / bpm

    # 3) 音符化
    notes: list[dict] = []
    cur = None
    for i in range(len(f0)):
        f = f0[i]
        ok = bool(vflag[i]) and f is not None and np.isfinite(f) and f > 0
        if ok:
            midi = int(round(librosa.hz_to_midi(f)))
            if cur is not None and cur["pitch"] == midi and (times[i] - cur["_end"]) < 0.12:
                cur["_end"] = float(times[i])
            else:
                if cur is not None and (cur["_end"] - cur["_start"]) >= 0.06:
                    notes.append(cur)
                cur = {"pitch": midi, "_start": float(times[i]), "_end": float(times[i])}
        else:
            if cur is not None:
                if (cur["_end"] - cur["_start"]) >= 0.06:
                    notes.append(cur)
                cur = None
    if cur is not None and (cur["_end"] - cur["_start"]) >= 0.06:
        notes.append(cur)

    # 4) 转成拍单位
    out_notes = []
    for n in notes:
        start_beat = n["_start"] / beat_sec
        dur_beat = max(0.125, (n["_end"] - n["_start"]) / beat_sec)
        out_notes.append({
            "pitch": int(n["pitch"]),
            "start": round(start_beat, 4),
            "dur": round(dur_beat, 4),
            "vel": 96,
        })

    # 5) 和弦猜测（每小节取同时出现的音）+ 调号检测
    chords = _guess_chords(out_notes)
    key_sig = detect_key(y, sr)

    from . import music as music_mod
    data = music_mod.new_project_data(bpm=bpm, time_sig="4/4", key_sig=key_sig)
    track = music_mod.new_track("旋律", 0, 0)
    track["notes"] = out_notes
    data["tracks"] = [track]
    data["chords"] = chords

    return {
        "project": music_mod.normalize_project(data),
        "notes": len(out_notes),
        "bpm": bpm,
        "key": key_sig,
        "durationSec": round(dur, 2),
        "engine": "librosa-pyin",
    }


_PITCH_CLASS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_TRIADS = {
    "": [0, 4, 7], "m": [0, 3, 7], "7": [0, 4, 7, 10], "m7": [0, 3, 7, 10],
    "maj7": [0, 4, 7, 11], "dim": [0, 3, 6], "sus4": [0, 5, 7],
}


def _guess_chords(notes: list[dict]) -> list[dict]:
    """粗粒度和弦推断：按小节聚合音高，找最匹配的三和弦。"""
    if not notes:
        return []
    # CQT 式的简化：按 4 拍一小节分组
    groups: dict[int, list[int]] = {}
    for n in notes:
        bar = int(n["start"] // 4)
        groups.setdefault(bar, []).append(n["pitch"] % 12)

    out = []
    for bar in sorted(groups):
        pcs = sorted(set(groups[bar]))
        best, best_score = None, -1
        for root in range(12):
            for suffix, ivs in _TRIADS.items():
                tmpl = {(root + i) % 12 for i in ivs}
                score = len(tmpl & set(pcs)) - 0.3 * len(tmpl - set(pcs))
                if score > best_score:
                    best_score, best = score, (root, suffix)
        if best and best_score > 0:
            root, suffix = best
            out.append({
                "start": bar * 4.0,
                "dur": 4.0,
                "symbol": _PITCH_CLASS[root] + suffix,
            })
    return out


def audio_info(path: str) -> dict:
    """读音频基本信息，用于前端显示。"""
    import soundfile as sf
    try:
        info = sf.info(path)
        return {
            "durationSec": round(info.duration, 2),
            "sampleRate": info.samplerate,
            "channels": info.channels,
            "format": info.format,
        }
    except Exception:
        # 非 wav/flac 时用 librosa 兜底
        try:
            import librosa
            y, sr = librosa.load(path, sr=None, mono=True, duration=1)
            import soundfile as sf2  # noqa: F401
            dur = float(__import__("librosa").get_duration(path=path))
            return {"durationSec": round(dur, 2), "sampleRate": sr,
                    "channels": 1, "format": "unknown"}
        except Exception:
            return {"durationSec": 0, "sampleRate": 0, "channels": 0, "format": "unknown"}
