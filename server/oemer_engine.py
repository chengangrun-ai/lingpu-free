"""oemer 第二套 OMR 引擎的本地封装。

为什么要封装：oemer 0.1.8 自带的两个 ONNX 模型用了负 pads 的 ConvTranspose，
新版 onnxruntime 直接拒绝加载（报 "pads must not contain negative values"）。
本模块先用 patch_oemer_onnx 产出的合法模型替换掉加载路径，再调用 oemer 本身，
不改 site-packages 里的任何文件。

实测路线：
  oemer.ete.extract + oemer 的 MusicXML 生成 = 端到端图片 → MusicXML。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

PATCHED = Path(__file__).resolve().parents[1] / "data" / "oemer_patched"


def patched_models_ready() -> tuple[bool, str]:
    need = ["checkpoints__seg_net__model.onnx", "checkpoints__unet_big__model.onnx"]
    missing = [n for n in need if not (PATCHED / n).is_file()]
    if missing:
        return False, f"缺补丁模型 {missing}；运行 tools/patch_oemer_onnx.py 生成"
    return True, "ok"


def _install_model_redirect():
    """把 oemer 的 inference 指向打过补丁的模型目录。

    oemer 里模型路径是 os.path.join(MODULE_PATH, "checkpoints/unet_big")，
    这里把 inference 函数包一层：识别到这两个目录就换成补丁目录。
    """
    from oemer import inference as inf_mod
    from oemer import ete

    original = inf_mod.inference
    if getattr(original, "_lp_redirect", False):
        return

    def redirected(model_path: str, *args, **kwargs):
        name = Path(model_path).name
        mapping = {
            "unet_big": PATCHED / "checkpoints__unet_big__model.onnx",
            "seg_net": PATCHED / "checkpoints__seg_net__model.onnx",
        }
        target = mapping.get(name)
        if target and target.is_file():
            tmpdir = Path(tempfile.mkdtemp(prefix="lp_oemer_"))
            (tmpdir / "model.onnx").write_bytes(target.read_bytes())
            src_meta = Path(model_path) / "metadata.pkl"
            if src_meta.is_file():
                (tmpdir / "metadata.pkl").write_bytes(src_meta.read_bytes())
            return original(str(tmpdir), *args, **kwargs)
        return original(model_path, *args, **kwargs)

    redirected._lp_redirect = True
    inf_mod.inference = redirected
    ete.inference = redirected


def recognize_score(image_path: str, out_dir: str | None = None) -> dict:
    """图片 → MusicXML（oemer）。返回 {musicxml, path, bytes}。"""
    ok, why = patched_models_ready()
    if not ok:
        raise RuntimeError(why)
    _install_model_redirect()

    from oemer.ete import extract

    out = Path(out_dir or tempfile.mkdtemp(prefix="lp_oemer_out_"))
    out.mkdir(parents=True, exist_ok=True)

    # oemer 内部用 cv2.imread 读图，Windows 上遇到中文路径会返回 None，
    # 随后 Image.fromarray(None) 报 "'NoneType' object has no attribute '__array_interface__'"。
    # 这里先把图复制到纯 ASCII 路径再交给它。
    src = Path(image_path)
    if not src.is_file():
        raise FileNotFoundError(str(src))
    staging = Path(tempfile.mkdtemp(prefix="lp_oemer_in_"))
    ascii_img = staging / f"input{src.suffix.lower() or '.png'}"
    ascii_img.write_bytes(src.read_bytes())

    args = _make_args(str(ascii_img), str(out))
    written = extract(args)
    written_path = Path(str(written))
    if not written_path.is_file():
        raise RuntimeError(f"oemer 未写出 MusicXML: {written}")
    xml = written_path.read_text(encoding="utf-8", errors="replace")
    if "<score" not in xml:
        raise RuntimeError("oemer 输出的文件不是 MusicXML")

    path = out / (src.stem + ".musicxml")
    path.write_text(xml, encoding="utf-8")
    return {"musicxml": xml, "path": str(path), "bytes": len(xml)}


def _make_args(image_path: str, out_dir: str):
    """按 oemer.ete.extract 需要的字段造一个 argparse.Namespace。"""
    import argparse

    return argparse.Namespace(
        img_path=str(image_path),
        use_tf=False,
        save_cache=False,
        debug=False,
        without_deskew=False,
        output_path=str(out_dir),
    )


if __name__ == "__main__":
    img = sys.argv[1] if len(sys.argv) > 1 else "test_scale.png"
    r = recognize_score(img)
    print("musicxml bytes:", r["bytes"], "->", r["path"])
    print("notes:", r["musicxml"].count("<note>"))
