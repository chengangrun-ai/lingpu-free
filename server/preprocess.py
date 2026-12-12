"""
图像预处理：大幅提升 OMR 识别率的预处理流水线。

原版 lingpu 的识别质量好，很大一部分来自预处理。这里实现：
  1. 自动灰度化
  2. 自适应二值化（Otsu / 局部自适应）
  3. 倾斜校正（Hough 直线检测谱线角度）
  4. 分辨率归一化（谱线间距调到 OMR 最优范围）
  5. 裁掉大片空白
  6. 去噪（小连通域过滤）
"""
from __future__ import annotations

import math
import os
from typing import Tuple

import cv2
import numpy as np


def _to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img
    if img.shape[2] == 4:
        return cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def _estimate_deskew_angle(gray: np.ndarray) -> float:
    """用水平投影方差法估算倾斜角（谱线是水平长直线，倾斜时投影会变糊）"""
    h, w = gray.shape
    # 缩到合适尺寸加速
    scale = min(1.0, 1200.0 / max(h, w))
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    # 二值化取暗部
    _, bw = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    best_angle = 0.0
    best_score = -1.0
    for angle in np.arange(-3.0, 3.01, 0.25):
        M = cv2.getRotationMatrix2D((bw.shape[1] / 2, bw.shape[0] / 2), angle, 1.0)
        rot = cv2.warpAffine(bw, M, (bw.shape[1], bw.shape[0]),
                             flags=cv2.INTER_NEAREST, borderValue=0)
        proj = rot.sum(axis=1).astype(np.float64)
        # 水平直线越多，投影方差越大（峰值越尖）
        score = float(np.var(proj))
        if score > best_score:
            best_score = score
            best_angle = float(angle)
    return best_angle


def _estimate_staff_spacing(binary_inv: np.ndarray) -> float:
    """估算谱线间距（像素），用于分辨率归一化"""
    h, w = binary_inv.shape
    # 每行黑像素数
    row_sum = binary_inv.sum(axis=1) / 255.0
    # 谱线行会有接近宽度的黑像素
    thresh = max(w * 0.35, 30)
    is_line = row_sum > thresh
    if is_line.sum() < 8:
        return 0.0
    # 找连续行组的中心，再算组间距离
    centers = []
    i = 0
    while i < h:
        if is_line[i]:
            j = i
            while j < h and is_line[j]:
                j += 1
            centers.append((i + j - 1) / 2.0)
            i = j
        else:
            i += 1
    if len(centers) < 6:
        return 0.0
    diffs = np.diff(centers)
    # 只取合理范围的间距（避免跨谱表）
    diffs = diffs[(diffs > 3) & (diffs < 80)]
    if len(diffs) == 0:
        return 0.0
    return float(np.median(diffs))


def preprocess_image(src_path: str, dst_path: str, opts: dict | None = None) -> dict:
    """预处理一张乐谱图片，写出优化后的 PNG，返回处理信息。"""
    o = {
        'denoise': True,
        'deskew': True,
        'binarize': True,
        'normalize_scale': True,
        'target_line_gap': 14,     # homr 最适应的谱线间距（像素）
        'crop_margin': 20,
        **(opts or {}),
    }

    raw = cv2.imdecode(np.fromfile(src_path, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if raw is None:
        raise ValueError(f'无法读取图片: {src_path}')

    info = {'orig_shape': list(raw.shape[:2])}

    gray = _to_gray(raw)

    # 1) 去噪
    if o['denoise']:
        gray = cv2.fastNlMeansDenoising(gray, None, h=7, templateWindowSize=7, searchWindowSize=21)

    # 2) 倾斜校正
    angle = 0.0
    if o['deskew']:
        angle = _estimate_deskew_angle(gray)
        if abs(angle) > 0.2:
            h, w = gray.shape
            M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
            gray = cv2.warpAffine(gray, M, (w, h),
                                  flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    info['deskew_angle'] = round(angle, 3)

    # 3) 二值化（先做一遍拿二值图用于分析）
    _, bw_inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # 4) 估算谱线间距 → 分辨率归一化
    gap = _estimate_staff_spacing(bw_inv) if o['normalize_scale'] else 0.0
    info['line_gap_before'] = round(gap, 2)
    if gap > 0 and o['normalize_scale']:
        target = o['target_line_gap']
        ratio = target / gap
        if 0.2 < ratio < 6.0 and abs(ratio - 1.0) > 0.12:
            new_w = int(gray.shape[1] * ratio)
            new_h = int(gray.shape[0] * ratio)
            # 限制最大尺寸，避免爆内存
            max_px = 40_000_000
            if new_w * new_h > max_px:
                shrink = math.sqrt(max_px / (new_w * new_h))
                new_w = int(new_w * shrink)
                new_h = int(new_h * shrink)
            interp = cv2.INTER_CUBIC if ratio > 1 else cv2.INTER_AREA
            gray = cv2.resize(gray, (new_w, new_h), interpolation=interp)
            info['scale_ratio'] = round(ratio, 3)

    # 5) 裁掉大片空白边
    if o['crop_margin'] is not None:
        _, bw2 = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        # 去掉孤立噪点
        kernel = np.ones((2, 2), np.uint8)
        bw2 = cv2.morphologyEx(bw2, cv2.MORPH_OPEN, kernel)
        coords = cv2.findNonZero(bw2)
        if coords is not None:
            x, y, ww, hh = cv2.boundingRect(coords)
            m = o['crop_margin']
            x0 = max(0, x - m)
            y0 = max(0, y - m)
            x1 = min(gray.shape[1], x + ww + m)
            y1 = min(gray.shape[0], y + hh + m)
            # 只在裁得明显时才裁
            if (x1 - x0) * (y1 - y0) < gray.shape[0] * gray.shape[1] * 0.98:
                gray = gray[y0:y1, x0:x1]
                info['cropped'] = [x0, y0, x1, y1]

    # 6) 最终输出：保持灰度（homr 需要灰度/彩色，不要太多噪点）
    #    轻微提高对比度
    gray = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX)
    # 若是白底黑字，确保对比度
    if np.mean(gray) < 128:
        gray = 255 - gray

    ext = os.path.splitext(dst_path)[1] or '.png'
    ok, buf = cv2.imencode(ext, gray)
    if not ok:
        raise RuntimeError('图片编码失败')
    buf.tofile(dst_path)

    info['out_shape'] = list(gray.shape[:2])
    return info


def preprocess_pdf_page(pdf_path: str, page_index: int, dst_path: str, dpi: int = 300) -> dict:
    """PDF 指定页 → 高 DPI 渲染 → 预处理"""
    import fitz  # PyMuPDF

    doc = fitz.open(pdf_path)
    try:
        if page_index < 0 or page_index >= len(doc):
            raise ValueError(f'页码越界: {page_index}')
        page = doc[page_index]
        zoom = dpi / 72.0
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY)
        tmp = dst_path + '.raw.png'
        pix.save(tmp)
    finally:
        doc.close()

    try:
        info = preprocess_image(tmp, dst_path, {'target_line_gap': 15})
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    info['dpi'] = dpi
    return info
