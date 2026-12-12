"""乐器体系 —— 对齐原站 lingpu.cn 的乐器命名与归并规则

从原站前端逆向出的真实定义（证据见 lingpu-re/out/instruments_dump.txt）：

1) 基名归并表（原站 score-layout.worker 里的 bases 映射）：
     钢琴  ← 钢琴 / 三角钢琴 / 风琴 / 管风琴
     吉他  ← 吉他 / 木吉他 / 古典吉他 / 尼龙吉他 / 电吉他 / 电吉他清音 / 电吉他失真
     贝斯  ← 贝斯 / 电贝斯 / 低音贝斯
     鼓    ← 鼓 / 架子鼓 / 打击乐
     弦乐  ← 弦乐 / 弦乐合奏 / 小提琴 / 中提琴 / 大提琴 / 竖琴
     人声  ← 人声 / 人声原声 / 人声合唱
     木管  ← 木管 / 长笛 / 单簧管 / 双簧管 / 萨克斯 / 笛子
     铜管  ← 铜管 / 小号 / 长号 / 圆号
     合成器 ← 合成器
     民乐  ← 古筝 / 二胡 / 琵琶

2) 音色后缀（原站实际出现过的 9 种）：
     钢琴·Splendid  木吉他·Shiny  吉他清音·Shiny  吉他失真·Shiny
     弦乐合奏·VSCO  贝斯·Black   鼓·DRSKit  鼓·Naked  鼓·Virtuosity

3) 乐器 → MIDI 音色号（原站硬编码）：
     人声80 主唱80 合唱80 和声80 钢琴0 贝斯33 鼓128 吉他24 古典吉他24
     木吉他25 电吉他清音27 电吉他失真30 弦乐48 主旋律80

4) 特殊轨：
     「人声·原声」= 不转 MIDI 的原声轨（richDataJson.kind == "vocal-original"）
     「xxx·分轨」= 导出时给分轨文件加的后缀
"""
from __future__ import annotations

# ---------------------------------------------------------------- 基名归并
BASES: dict[str, list[str]] = {
    "钢琴": ["钢琴", "三角钢琴", "风琴", "管风琴"],
    "吉他": ["吉他", "木吉他", "古典吉他", "尼龙吉他", "电吉他",
             "电吉他清音", "电吉他失真"],
    "贝斯": ["贝斯", "电贝斯", "低音贝斯"],
    "鼓": ["鼓", "架子鼓", "打击乐"],
    "弦乐": ["弦乐", "弦乐合奏", "小提琴", "中提琴", "大提琴", "竖琴"],
    "人声": ["人声", "人声原声", "人声合唱", "主唱", "主旋律", "合唱", "和声"],
    "木管": ["木管", "长笛", "单簧管", "双簧管", "萨克斯", "笛子"],
    "铜管": ["铜管", "小号", "长号", "圆号"],
    "合成器": ["合成器"],
    "民乐": ["古筝", "二胡", "琵琶", "琵琶"],
    "电钢琴": ["电钢琴"],
    "打击乐组": ["电子打击乐", "808 鼓机"],
}

BASE_TO_GROUP: dict[str, str] = {
    base: group for group, bases in BASES.items() for base in bases
}

# ---------------------------------------------------------------- MIDI 音色号
MIDI_PROGRAM: dict[str, int] = {
    "人声": 80, "主唱": 80, "合唱": 80, "和声": 80, "主旋律": 80,
    "钢琴": 0, "电钢琴": 4, "三角钢琴": 0, "风琴": 19, "管风琴": 20,
    "贝斯": 33, "电贝斯": 33, "低音贝斯": 33,
    "鼓": 128, "架子鼓": 128, "打击乐": 128,
    "吉他": 24, "古典吉他": 24, "尼龙吉他": 24, "电吉他": 27,
    "木吉他": 25, "电吉他清音": 27, "电吉他失真": 30,
    "弦乐": 48, "弦乐合奏": 48, "小提琴": 40, "中提琴": 41,
    "大提琴": 42, "竖琴": 46,
    "长笛": 73, "单簧管": 71, "双簧管": 68, "萨克斯": 65, "笛子": 73,
    "小号": 56, "长号": 57, "圆号": 60,
    "合成器": 81,
    "古筝": 105, "二胡": 110, "琵琶": 105,
}

# ---------------------------------------------------------------- 音色后缀
TIMBRE_SUFFIX: dict[str, str] = {
    "钢琴": "Splendid",
    "木吉他": "Shiny",
    "吉他清音": "Shiny",
    "吉他失真": "Shiny",
    "电吉他清音": "Shiny",
    "弦乐合奏": "VSCO",
    "贝斯": "Black",
    "鼓": "Virtuosity",
}

# 原站「鼓」的三个音色
DRUM_TIMBRES = ("DRSKit", "Naked", "Virtuosity")


def split_timbre(name: str) -> tuple[str, str | None]:
    """把「钢琴·Splendid」拆成 ('钢琴', 'Splendid')"""
    if "·" in name:
        base, suf = name.split("·", 1)
        return base, suf
    return name, None


def group_of(name: str) -> str:
    """乐器名 → 归并组（钢琴/吉他/贝斯/鼓/弦乐/人声/…）"""
    base, _ = split_timbre(name)
    return BASE_TO_GROUP.get(base, base)


def midi_program(name: str) -> int:
    """乐器名 → MIDI 音色号"""
    base, _ = split_timbre(name)
    return MIDI_PROGRAM.get(base, 0)


def normalize(name: str) -> str:
    """把 demucs 的 stem 名映射成原站风格的中文乐器名。

    demucs htdemucs 6s 的 stem: drums / bass / guitar / piano / vocals / other
    """
    m = {
        "drums": "鼓",
        "bass": "贝斯",
        "guitar": "吉他",
        "piano": "钢琴",
        "vocals": "人声",
        "other": "其他",
    }
    return m.get(name, name)


def with_timbre(name: str, timbre: str | None = None) -> str:
    """按原站口径加音色后缀"""
    if timbre:
        return f"{name}·{timbre}"
    suf = TIMBRE_SUFFIX.get(name)
    return f"{name}·{suf}" if suf else name


def is_vocal_original(name: str) -> bool:
    """判断是不是「人声·原声」轨（原站特殊轨，不转 MIDI）"""
    return name in ("人声·原声", "人声原声")


def split_suffix_for_export(name: str) -> str:
    """导出时给分轨文件加「·分轨」后缀（原站口径）"""
    return f"{name}·分轨"
