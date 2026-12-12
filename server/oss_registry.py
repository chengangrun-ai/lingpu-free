"""10 个开源项目 → 本项目功能 对照登记表 + 运行时自检。

每一项都对应一个真实能力，登记表里写清楚：
  - 上游仓库地址
  - 在本项目里负责哪块功能
  - 落地到哪个文件 / 哪个接口
  - 现在能不能用（运行时真实 import + 真实调用，不是写死 true）

自检结果写入 lingpu-re/out/oss_registry_status.json。
"""
from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
OUT_DIR = PROJECT.parent / "lingpu-re" / "out"
OUT_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------- 登记表
# capability: 用一句话说明它在本项目里填的是哪个功能缺口
REGISTRY: list[dict] = [
    {
        "n": 1,
        "name": "Demucs (htdemucs_6s)",
        "repo": "https://github.com/facebookresearch/demucs",
        "license": "MIT",
        "capability": "音频六轨分离：人声/鼓/贝斯/吉他/钢琴/其他",
        "wired_into": ["server/separate6.py", "server/transcribe_modes.py",
                       "POST /api/v1/upload-audio/{uid}/complete"],
        "probe": "demucs",
    },
    {
        "n": 2,
        "name": "Basic Pitch",
        "repo": "https://github.com/spotify/basic-pitch",
        "license": "Apache-2.0",
        "capability": "多音符识别：把每条分轨转成音符（复音，非单旋律）",
        "wired_into": ["server/transcribe_modes.py:_notes_from_audio",
                       "POST /api/v1/upload-audio/{uid}/complete"],
        "probe": "basic_pitch",
    },
    {
        "n": 3,
        "name": "piano_transcription_inference",
        "repo": "https://github.com/qiuqiangkong/piano_transcription_inference",
        "license": "MIT",
        "capability": "钢琴专用高精度转录（已实测对比，精度不占优，作为可选引擎保留）",
        "wired_into": ["server/piano_engine.py", "GET /api/v1/engines"],
        "probe": "piano_transcription_inference",
    },
    {
        "n": 4,
        "name": "homr",
        "repo": "https://github.com/liebharc/homr",
        "license": "MIT",
        "capability": "乐谱图片/PDF → MusicXML 识谱（主引擎）",
        "wired_into": ["server/engines.py:recognize_score",
                       "POST /api/v1/score-import/tasks"],
        "probe": "homr",
    },
    {
        "n": 5,
        "name": "oemer",
        "repo": "https://github.com/BreezeWhite/oemer",
        "license": "MIT",
        "capability": "第二套端到端 OMR 引擎（与 homr 交叉验证）",
        "wired_into": ["server/oemr_engine.py", "GET /api/v1/engines"],
        "probe": "oemer",
    },
    {
        "n": 6,
        "name": "music21",
        "repo": "https://github.com/cuthbertLab/music21",
        "license": "BSD-3-Clause",
        "capability": "MusicXML 读写 + 乐理对象（导谱/读谱）",
        "wired_into": ["server/music.py:musicxml_to_project",
                       "server/score_export.py:project_to_musicxml",
                       "POST /api/v1/projects/{pid}/export-musicxml"],
        "probe": "music21",
    },
    {
        "n": 7,
        "name": "Verovio",
        "repo": "https://github.com/rism-digital/verovio",
        "license": "LGPL-3.0",
        "capability": "五线谱排版引擎：MusicXML → SVG / PDF 谱面",
        "wired_into": ["server/score_export.py:render_score_pdf",
                       "GET /api/v1/projects/{pid}/score.pdf"],
        "probe": "verovio",
    },
    {
        "n": 8,
        "name": "pretty_midi",
        "repo": "https://github.com/craffel/pretty-midi",
        "license": "MIT",
        "capability": "MIDI 读写与校验（导出后回读证明能被别的软件打开）",
        "wired_into": ["server/music.py:project_to_midi 校验",
                       "GET /api/v1/projects/{pid}/export-musicxml?verify=1"],
        "probe": "pretty_midi",
    },
    {
        "n": 9,
        "name": "librosa",
        "repo": "https://github.com/librosa/librosa",
        "license": "ISC",
        "capability": "速度/调性/鼓点检测，音频基础分析",
        "wired_into": ["server/engines.py:transcribe_audio",
                       "server/transcribe_modes.py:_drum_notes"],
        "probe": "librosa",
    },
    {
        "n": 10,
        "name": "audio-separator (UVR 生态)",
        "repo": "https://github.com/nomadkaraoke/python-audio-separator",
        "license": "MIT",
        "capability": "备用分离模型库（169 个模型），用于对比选型",
        "wired_into": ["server/oss_registry.py（自检）",
                       "lingpu-re/out/OPENSOURCE_MODEL_SURVEY.md"],
        "probe": "audio_separator",
    },
]


# ---------------------------------------------------------------- 自检
def probe_demucs() -> dict:
    import demucs
    from demucs.pretrained import _parse_remote_files, REMOTE_ROOT
    cache = Path.home() / ".cache" / "torch" / "hub" / "checkpoints"
    weights = list(cache.glob("5c90dfd2-34c22ccb*.th"))
    return {"version": getattr(demucs, "__version__", "?"),
            "six_source_weights_present": bool(weights),
            "weights_bytes": weights[0].stat().st_size if weights else 0}


def probe_basic_pitch() -> dict:
    from basic_pitch.inference import predict  # noqa: F401
    import basic_pitch
    return {"importable": True, "version": getattr(basic_pitch, "__version__", "installed")}


def probe_pti() -> dict:
    import piano_transcription_inference as p
    ckpt = Path.home() / "piano_transcription_inference_data" / "note_F1=0.9677_pedal_F1=0.9186.pth"
    return {"importable": True,
            "checkpoint_present": ckpt.is_file(),
            "checkpoint_bytes": ckpt.stat().st_size if ckpt.is_file() else 0}


def probe_homr() -> dict:
    from homr.segmentation.config import segnet_path_onnx
    from homr.transformer.configs import default_config
    fp = default_config.filepaths
    paths = [segnet_path_onnx, fp.encoder_path, fp.decoder_path]
    return {"importable": True,
            "model_files": len(paths),
            "all_present": all(os.path.exists(p) for p in paths)}


def probe_oemer() -> dict:
    import oemer
    from oemer import ete  # noqa: F401
    exe = Path(sys.executable).parent / "Scripts" / "oemer.exe"
    return {"importable": True,
            "cli_present": exe.is_file(),
            "module": str(Path(oemer.__file__).parent)}


def probe_music21() -> dict:
    import music21
    from music21 import stream, note  # noqa: F401
    return {"importable": True, "version": music21.__version__}


def probe_verovio() -> dict:
    import verovio
    tk = verovio.toolkit()
    return {"importable": True, "toolkit": type(tk).__name__}


def probe_pretty_midi() -> dict:
    import pretty_midi
    return {"importable": True, "version": pretty_midi.__version__}


def probe_librosa() -> dict:
    import librosa
    return {"importable": True, "version": librosa.__version__}


def probe_audio_separator() -> dict:
    import audio_separator
    from audio_separator.separator import Separator  # noqa: F401
    return {"importable": True,
            "version": getattr(audio_separator, "__version__", "installed")}


PROBES = {
    "demucs": probe_demucs,
    "basic_pitch": probe_basic_pitch,
    "piano_transcription_inference": probe_pti,
    "homr": probe_homr,
    "oemer": probe_oemer,
    "music21": probe_music21,
    "verovio": probe_verovio,
    "pretty_midi": probe_pretty_midi,
    "librosa": probe_librosa,
    "audio_separator": probe_audio_separator,
}


def check_all(verbose: bool = True) -> dict:
    rows = []
    for item in REGISTRY:
        fn = PROBES[item["probe"]]
        t0 = time.time()
        try:
            detail = fn()
            ok = True
        except Exception as exc:  # noqa: BLE001
            detail = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
            ok = False
        row = {**{k: item[k] for k in ("n", "name", "repo", "license", "capability",
                                       "wired_into")},
               "available": ok, "seconds": round(time.time() - t0, 2), "detail": detail}
        rows.append(row)
        if verbose:
            mark = "OK  " if ok else "FAIL"
            print(f"[{mark}] {item['n']:2d}. {item['name']:<34s} {item['capability']}")
            if not ok:
                print(f"        {detail}")
    summary = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "python": sys.version.split()[0],
        "total": len(rows),
        "available": sum(1 for r in rows if r["available"]),
        "rows": rows,
    }
    (OUT_DIR / "oss_registry_status.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    if verbose:
        print(f"\n可运行 {summary['available']}/{summary['total']}")
        print("WROTE", OUT_DIR / "oss_registry_status.json")
    return summary


def engine_capabilities() -> dict:
    """给前端 /api/v1/engines 用的能力表（不写死，现场探）。"""
    caps = {}
    for item in REGISTRY:
        try:
            PROBES[item["probe"]]()
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        caps[item["name"]] = {
            "repo": item["repo"], "license": item["license"],
            "capability": item["capability"], "available": ok,
        }
    return caps


if __name__ == "__main__":
    check_all()
