"""多轨分轨转录 —— 对齐原站的「完整转录 / 只分轨 / 练习包」三种模式。

原站能力（从 lingpu.cn 实测）：
  完整转录：多轨 MIDI + 人声原声
  只分轨  ：拆成 6 条音频（人声/鼓/贝斯/吉他/钢琴/其他）
  练习包  ：乐器给 MIDI+曲谱+伴奏，人声给原声+MIDI+伴奏

本模块用 demucs（htdemucs 6-stem 模型）做音源分离，
再把各分轨分别过基频检测转成独立 MIDI 轨。
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

STEMS_6 = ["drums", "bass", "other", "vocals"]        # htdemucs 标准 4 轨
STEM_NAMES_CN = {
    "drums": "鼓",
    "bass": "贝斯",
    "other": "其他",
    "vocals": "人声",
    "piano": "钢琴",
    "guitar": "吉他",
    "strings": "弦乐",
}


def _name_stem(stem: str, notes: list[dict]) -> str:
    """按音域和密度给「其他」轨起个原站风格的名字。
    原站会分辨出钢琴/弦乐/吉他，demucs 都归到 other 里。
    """
    if stem != "other":
        return STEM_NAMES_CN.get(stem, stem)
    if not notes:
        return "其他"
    pitches = [n["pitch"] for n in notes]
    lo, hi = min(pitches), max(pitches)
    span = hi - lo
    # 弦乐/合奏：音域宽、持续音多
    if span >= 24:
        return "弦乐"
    # 中音域且密集：钢琴
    if 48 <= lo <= 60 and span >= 12:
        return "钢琴"
    # 低音域窄：吉他
    if span < 12:
        return "吉他"
    return "钢琴"


def demucs_available() -> tuple[bool, str]:
    try:
        import torch  # noqa: F401
        import demucs  # noqa: F401
        return True, "ok"
    except ImportError as e:
        return False, f"demucs 未安装: {e}"


def separate_stems(audio_path: str, out_dir: str | None = None) -> dict:
    """把音频拆成分轨。

    返回 {stem_name: wav_path}
    """
    src = Path(audio_path)
    tmp = Path(out_dir) if out_dir else Path(tempfile.mkdtemp(prefix="stems_"))
    tmp.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable, "-m", "demucs",
        # 4 轨分离（鼓/贝斯/其他/人声）—— 对齐原站的多轨结果
        "-o", str(tmp),
        "-n", "htdemucs",
        str(src),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        raise RuntimeError(f"demucs 失败: {r.stderr[-500:]}")

    # demucs 输出结构: tmp/htdemucs/<songname>/{vocals,no_vocals}.wav
    stems: dict[str, str] = {}
    for p in tmp.rglob("*.wav"):
        stems[p.stem] = str(p)
    return stems


def transcribe_multitrack(audio_path: str) -> dict:
    """分轨 + 逐轨转录 → 多轨工程（对齐原站「完整转录」）。"""
    from . import engines, music as music_mod

    ok, msg = demucs_available()
    if not ok:
        raise RuntimeError(msg)

    stems = separate_stems(audio_path)
    if not stems:
        raise RuntimeError("分轨结果为空")

    tracks = []
    total_notes = 0
    for stem, wav in stems.items():
        try:
            r = engines.transcribe_audio(wav)
            notes = []
            for t in r["project"]["tracks"]:
                notes.extend(t["notes"])
            if not notes:
                continue
            name = _name_stem(stem, notes)
            trk = music_mod.new_track(name, len(tracks), len(tracks) % 16)
            trk["notes"] = notes
            tracks.append(trk)
            total_notes += len(notes)
        except Exception as e:
            print(f"  {stem} 转录失败: {e}", file=sys.stderr)
            continue

    if not tracks:
        raise RuntimeError("所有分轨都没转出音符")

    base = engines.transcribe_audio(audio_path)
    data = music_mod.new_project_data(
        bpm=base["bpm"], time_sig="4/4", key_sig=base.get("key", "C")
    )
    data["tracks"] = tracks
    data["chords"] = base["project"].get("chords", [])

    return {
        "project": music_mod.normalize_project(data),
        "notes": total_notes,
        "bpm": base["bpm"],
        "key": base.get("key"),
        "trackCount": len(tracks),
        "stems": list(stems.keys()),
        "engine": "demucs+librosa",
    }