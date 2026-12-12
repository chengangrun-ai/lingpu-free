"""下载 homr OMR 模型（约 157MB）。首次启动前跑一次：
    python -m server.setup_models
"""
from __future__ import annotations

import os


def main():
    from homr.segmentation.config import segnet_path_onnx
    from homr.transformer.configs import default_config
    from homr import download_utils

    base = "https://github.com/liebharc/homr/releases/download/onnx_checkpoints/"
    fp = default_config.filepaths
    targets = [segnet_path_onnx, fp.encoder_path, fp.decoder_path]

    total_missing = 0
    for m in targets:
        if os.path.exists(m) and os.path.getsize(m) > 1_000_000:
            print(f"[跳过] 已存在 {os.path.basename(m)} "
                  f"({os.path.getsize(m)//1024//1024} MB)")
            continue
        total_missing += 1
        name = os.path.splitext(os.path.basename(m))[0] + ".zip"
        zp = os.path.join(os.path.dirname(m), name)
        print(f"[下载] {name} ...")
        download_utils.download_file(base + name, zp)
        download_utils.unzip_file(zp, os.path.dirname(m))
        try:
            os.remove(zp)
        except OSError:
            pass
        print(f"[完成] {os.path.basename(m)} = {os.path.getsize(m)} bytes")

    if total_missing == 0:
        print("\n全部模型已就绪，OMR 可以直接用。")
    else:
        print(f"\n下载完成 {total_missing} 个模型。")


if __name__ == "__main__":
    main()
