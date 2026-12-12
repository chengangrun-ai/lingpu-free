"""官方 htdemucs_6s 六源分离（真实六路模型输出，不做频谱伪造）。

已核对 Demucs 官方 htdemucs_6s.yaml 指向 experimental 6-source 权重：
5c90dfd2-34c22ccb.th。该模型实际输出源为：
  drums / bass / other / vocals / guitar / piano
对外按原站顺序映射为：人声、鼓、贝斯、吉他、钢琴、其他。
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

MODEL_NAME = "htdemucs_6s"
MODEL_SOURCE_ORDER = ("drums", "bass", "other", "vocals", "guitar", "piano")
ORIGINAL_ORDER = ("vocals", "drums", "bass", "guitar", "piano", "other")
SOURCE_TO_CN = {
    "vocals": "人声", "drums": "鼓", "bass": "贝斯",
    "guitar": "吉他", "piano": "钢琴", "other": "其他",
}
MODEL_SHA256_PREFIX = "5c90dfd2-34c22ccb"


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _expected_track_dir(work: Path, src: Path) -> Path:
    # Demucs derives its output subdirectory from the source file stem.
    return work / MODEL_NAME / src.stem


def _validate_output(track_dir: Path) -> dict[str, str] | None:
    if not track_dir.is_dir():
        return None
    result = {}
    for stem in MODEL_SOURCE_ORDER:
        p = track_dir / f"{stem}.wav"
        if not p.is_file() or p.stat().st_size <= 44:
            return None
        result[stem] = str(p)
    # Exact six outputs only: no silence padding, no extra guessed channels.
    actual = {p.stem for p in track_dir.glob("*.wav")}
    if actual != set(MODEL_SOURCE_ORDER):
        return None
    return {k: result[k] for k in ORIGINAL_ORDER}


def six_model_available() -> tuple[bool, str]:
    """检查本机是否存在大小合理的模型文件；不代表文件完整或模型加载成功。"""
    try:
        from demucs.pretrained import _parse_remote_files, REMOTE_ROOT
        models = _parse_remote_files(REMOTE_ROOT / "files.txt")
        model_url = next((v for k, v in models.items() if k == MODEL_SHA256_PREFIX[:8]), None)
        cache = Path.home() / ".cache" / "torch" / "hub" / "checkpoints" / f"{MODEL_SHA256_PREFIX}.th"
        if cache.is_file() and cache.stat().st_size > 10_000_000:
            return True, f"cached {cache.stat().st_size} bytes"
        return False, f"htdemucs_6s checkpoint not cached ({model_url or MODEL_SHA256_PREFIX})"
    except Exception as exc:
        return False, f"Demucs check failed: {type(exc).__name__}: {exc}"


def separate_6(audio_path: str, out_dir: str | None = None) -> dict[str, str]:
    """输出六个模型真实分离的 WAV，返回原站顺序的 source→path 字典。

    缺任一 stem 就明确失败；绝不生成静音假轨或复制音频凑六条。
    同一输入复用已有的、六文件齐全的分离结果。
    """
    src = Path(audio_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(src)
    ok, detail = six_model_available()
    if not ok:
        raise RuntimeError(detail)

    # 用输入摘要做缓存键，防止同名不同内容复用错结果。
    digest = _digest(src)
    root = (Path(out_dir).resolve() if out_dir else
            Path(__file__).resolve().parents[1] / "data" / "demucs6")
    work = root / digest
    work.mkdir(parents=True, exist_ok=True)
    marker = work / ".completed"
    cached = _validate_output(_expected_track_dir(work, src)) if marker.is_file() else None
    if cached and marker.read_text(encoding="ascii").strip() == digest:
        return cached

    cmd = [sys.executable, "-m", "demucs", "-n", MODEL_NAME, "-o", str(work), str(src)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if proc.returncode != 0:
        raise RuntimeError(
            f"{MODEL_NAME} failed ({proc.returncode}): {proc.stderr[-2500:]}"
        )
    result = _validate_output(_expected_track_dir(work, src))
    if result is None:
        track_dir = _expected_track_dir(work, src)
        observed = sorted(p.name for p in track_dir.glob("*.wav")) if track_dir.exists() else []
        raise RuntimeError(f"六轨完整性检查失败；观察到 {observed}")
    marker.write_text(digest, encoding="ascii")
    return result


def six_track_names() -> list[str]:
    return [SOURCE_TO_CN[k] for k in ORIGINAL_ORDER]
