"""生成一张真实可识别的五线谱图片（用于测试 OMR 引擎）。
用 PIL 绘制：高音谱号（用 Bravura 风格的字形替代方案：用 unicode 𝄞 或直接用标准符号）+ 音符 + 小节线。
"""
from PIL import Image, ImageDraw, ImageFont
import math, os, sys

W, H = 2200, 900
LINE_GAP = 16          # 谱线间距
STAFF_H = LINE_GAP * 4 # 5 线共 4 个间距
LEFT = 140
RIGHT = W - 100

img = Image.new("RGB", (W, H), "white")
d = ImageDraw.Draw(img)

def load_font(size):
    for p in [
        r"C:\Windows\Fonts\seguisym.ttf",
        r"C:\Windows\Fonts\DejaVuSans.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\times.ttf",
    ]:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()

sym_font = load_font(int(LINE_GAP * 4.2))
txt_font = load_font(int(LINE_GAP * 2.4))

def draw_staff(top):
    for i in range(5):
        y = top + i * LINE_GAP
        d.line([(LEFT, y), (RIGHT, y)], fill="black", width=2)

def draw_clef(top, x):
    # 高音谱号 U+1D11E
    try:
        d.text((x, top - LINE_GAP * 1.2), "\U0001D11E", font=sym_font, fill="black")
    except Exception:
        # 退化：画一个 G 加弧
        d.text((x, top), "G", font=txt_font, fill="black")

def draw_time_sig(top, x, num="4", den="4"):
    f = load_font(int(LINE_GAP * 3.0))
    d.text((x, top - LINE_GAP * 0.4), num, font=f, fill="black")
    d.text((x, top + LINE_GAP * 1.6), den, font=f, fill="black")

# 音符位置：以谱线为基准，pitch 越高 y 越小
# 高音谱号：E4 在最下线。用 step 表示"距最低线的半音步数"
def note_y(top, step):
    # step: 0 = 最低线(E4)；每 +1 上移半个间距（一线/一间）
    base = top + STAFF_H
    return base - (step * LINE_GAP / 2.0)

def draw_note(top, x, step, filled=True, stem_up=True, dur_beats=1.0):
    y = note_y(top, step)
    rx, ry = LINE_GAP * 0.62, LINE_GAP * 0.46
    # 符头（倾斜椭圆）
    d.ellipse([x - rx, y - ry, x + rx, y + ry], fill="black" if filled else "white",
              outline="black", width=2)
    # 符干
    sx = x + rx - 1 if stem_up else x - rx + 1
    ex = y - LINE_GAP * 3.4 if stem_up else y + LINE_GAP * 3.4
    d.line([(sx, y), (sx, ex)], fill="black", width=2)
    return (sx, ex, stem_up, dur_beats)

def draw_flag(stem, n_flags=1):
    sx, ex, up, _ = stem
    for k in range(n_flags):
        off = k * LINE_GAP * 0.8
        if up:
            d.arc([sx, ex - LINE_GAP * 0.6 + off, sx + LINE_GAP * 1.5, ex + LINE_GAP * 1.0 + off],
                  300, 90, fill="black", width=2)
        else:
            d.arc([sx - LINE_GAP * 1.5, ex - LINE_GAP * 1.0 - off, sx, ex + LINE_GAP * 0.6 - off],
                  90, 240, fill="black", width=2)

def draw_barline(x, top):
    d.line([(x, top), (x, top + STAFF_H)], fill="black", width=3)

# ===== 布局：两组谱表 =====
systems = [110, 480]
BEATS_PER_BAR = 4
BARS_PER_SYSTEM = 4

# C 大调音阶音级（E4 起）：E F G A B C5 D5 E5 F5 G5
scale_steps = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]

for si, top in enumerate(systems):
    draw_staff(top)
    draw_clef(top, LEFT + 8)
    draw_time_sig(top, LEFT + LINE_GAP * 5.5)

    bar_w = (RIGHT - (LEFT + LINE_GAP * 9)) / BARS_PER_SYSTEM
    note_idx = 0

    for b in range(BARS_PER_SYSTEM):
        bar_left = LEFT + LINE_GAP * 9 + b * bar_w
        draw_barline(bar_left, top)
        step_per_note = 2.0  # 每个音占 2 个"半格"= 一度
        pos_in_bar = [0.25, 0.5, 0.75, 1.0] if si == 0 else [0.3, 0.55, 0.8, 1.0]
        for pi, frac in enumerate(pos_in_bar):
            step = scale_steps[note_idx % len(scale_steps)] + si * 2
            note_idx += 1
            x = bar_left + bar_w * frac - LINE_GAP
            draw_note(top, x, step, stem_up=(step < 5))
    draw_barline(RIGHT, top)
    # 结束线
    d.line([(RIGHT - 6, top), (RIGHT - 6, top + STAFF_H)], fill="black", width=6)

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_scale.png")
img.save(out)
print("saved", out, img.size)
