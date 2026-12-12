"""曲谱导出：工程 → MusicXML（music21）→ SVG/PDF（Verovio）。

覆盖原站「导出总谱 / 分谱」这条链路：
  原站前端用自带 MusicXML 拼装 + 自带排版，本地用 music21 + Verovio 两个开源库做同一件事。

用法（被 bridge.py 调用）：
  project_to_musicxml(data, title=...)      -> str
  render_score_svg(xml, pages=...)          -> list[str]  每页一个 SVG
  render_score_pdf(xml, out_path)           -> Path
"""
from __future__ import annotations

import io
import re
from pathlib import Path


# ---------------------------------------------------------------- 工程 → MusicXML
_ACCIDENTAL_BY_FIFTHS = {
    0: {}, 1: {6: "#"}, 2: {6: "#", 1: "#"}, 3: {6: "#", 1: "#", 8: "#"},
    4: {6: "#", 1: "#", 8: "#", 3: "#"}, 5: {6: "#", 1: "#", 8: "#", 3: "#", 10: "#"},
    6: {6: "#", 1: "#", 8: "#", 3: "#", 10: "#", 5: "#"},
    -1: {10: "b"}, -2: {10: "b", 3: "b"}, -3: {10: "b", 3: "b", 8: "b"},
    -4: {10: "b", 3: "b", 8: "b", 1: "b"},
    -5: {10: "b", 3: "b", 8: "b", 1: "b", 5: "b"},
    -6: {10: "b", 3: "b", 8: "b", 1: "b", 5: "b", 0: "b"},
}

_SHARP_SPELL = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_FLAT_SPELL = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

_STEP_OF = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def _split_spelling(name: str) -> tuple[str, int]:
    step = name[0].upper()
    alt = 0
    rest = name[1:]
    while rest and rest[0] in "#b":
        alt += 1 if rest[0] == "#" else -1
        rest = rest[1:]
    return step, alt


def _pitch_name_for(midi: int, fifths: int) -> tuple[str, int]:
    """按调号选升/降拼法，返回 (step, alter)。"""
    pc = midi % 12
    table = _FLAT_SPELL if fifths < 0 else _SHARP_SPELL
    spelled = table[pc]
    return _split_spelling(spelled)


def _duration_to_type(quarters: float) -> str:
    """把拍数换算成 MusicXML 的 note type。"""
    table = [(4.0, "whole"), (3.0, "half"), (2.0, "half"), (1.5, "quarter"),
             (1.0, "quarter"), (0.75, "eighth"), (0.5, "eighth"),
             (0.375, "16th"), (0.25, "16th"), (0.125, "32nd")]
    for beats, name in table:
        if quarters >= beats - 1e-6:
            return name
    return "32nd"


def _divisions(bpm: float) -> int:  # noqa: ARG001
    # 480 与原站 PPQ 一致，谱面能表达三连音
    return 480


def project_to_musicxml(data: dict, title: str = "未命名工程",
                        fifths: int | None = None,
                        chords: list[tuple[float, str]] | None = None) -> str:
    """把本地工程 JSON 写成标准 MusicXML（partwise 4.0，可被 MuseScore 打开）。

    只写真正有音符的轨；分轨音频轨（richDataJson）跳过，因为谱面表达不了音频。

    chords: [(拍位置, 和弦标签)]，例如 [(0.0, "Ab"), (4.0, "Bbm7")]。
    传 None 时自动从音符估一遍（chords2），这样导出的谱子自带和弦符号框。
    """
    tracks = []
    for tr in data.get("tracks") or []:
        if tr.get("richDataJson"):
            continue
        notes = tr.get("notes") or []
        if not notes:
            continue
        tracks.append((tr, notes))
    if not tracks:
        raise ValueError("工程里没有可排版的音符")

    bpm = float(data.get("bpm") or 120)
    try:
        num, den = str(data.get("timeSignature") or "4/4").split("/")
        num, den = int(num), int(den)
    except (ValueError, AttributeError):
        num, den = 4, 4
    if fifths is None:
        fifths = _fifths_from_key(str(data.get("keySignature") or "C"))
    div = _divisions(bpm)
    beats_per_bar = max(1, num)

    if chords is None:
        chords = _chords_from_project(data)
    # 和弦符号只写在第一声部（惯例：总谱上方一条和弦轨）
    harmony_by_part: dict[str, list[tuple[float, str]]] = {}
    if chords:
        harmony_by_part["P1"] = chords

    parts_xml: list[str] = []
    part_list: list[str] = []

    for idx, (tr, notes) in enumerate(tracks, start=1):
        pid = f"P{idx}"
        name = str(tr.get("name") or f"轨道{idx}")
        program = int(tr.get("instrument") or 0)
        if program >= 128:
            program = 0
        part_list.append(
            f'<score-part id="{pid}"><part-name>{_esc(name)}</part-name>'
            f'<midi-instrument id="{pid}-I1"><midi-channel>{idx}</midi-channel>'
            f'<midi-program>{program + 1}</midi-program></midi-instrument></score-part>')

        # 按拍数把音符铺进小节，遇到超界就开新小节
        events: list[tuple[float, int, float, int]] = []
        for n in notes:
            events.append((float(n["start"]), int(n["pitch"]),
                           float(n["dur"]), int(n.get("vel", 96))))
        events.sort()

        measures: list[str] = []
        cursor = 0.0
        cur_notes: list[tuple[float, int, float, int]] = []
        bar_start = 0.0
        part_harmonies = harmony_by_part.get(pid) or []
        for ev in events:
            start, pitch, dur, vel = ev
            bar_index = int(start // beats_per_bar)
            target_bar_start = bar_index * beats_per_bar
            while target_bar_start > bar_start:
                # 先补完当前小节（含休止）
                measures.append(_measure_xml(len(measures) + 1, bar_start,
                                             beats_per_bar, cur_notes, div, fifths,
                                             first=(len(measures) == 0),
                                             num=num, den=den, bpm=bpm,
                                             beats=beats_per_bar,
                                             harmonies=part_harmonies))
                cur_notes = []
                bar_start += beats_per_bar
            cur_notes.append(ev)
            cursor = max(cursor, start + dur)
        if cur_notes or not measures:
            while bar_start < cursor or not measures:
                measures.append(_measure_xml(len(measures) + 1, bar_start,
                                             beats_per_bar, cur_notes, div, fifths,
                                             first=(len(measures) == 0),
                                             num=num, den=den, bpm=bpm,
                                             beats=beats_per_bar,
                                             harmonies=part_harmonies))
                cur_notes = []
                bar_start += beats_per_bar
                if bar_start > cursor:
                    break

        parts_xml.append(
            f'<part id="{pid}">' + "".join(measures) + "</part>")

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
        '"http://www.musicxml.org/dtds/partwise.dtd">\n'
        '<score-partwise version="4.0">'
        f"<work><work-title>{_esc(title)}</work-title></work>"
        f"<movement-title>{_esc(title)}</movement-title>"
        f'<identification><encoding><software>Lingpu-Free Verovio/music21</software>'
        f"</encoding></identification>"
        f"<part-list>{''.join(part_list)}</part-list>"
        + "".join(parts_xml) +
        "</score-partwise>"
    )


def _esc(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _fifths_from_key(key_sig: str) -> int:
    """调名 → 五度圈位置（原站这首歌是 Ab，对应 -4，不是 11）。"""
    ks = (key_sig or "C").strip()
    major = {"C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "C#": 7,
             "F": -1, "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5, "Gb": -6, "Cb": -7}
    minor = {"Am": 0, "Em": 1, "Bm": 2, "F#m": 3, "C#m": 4, "G#m": 5,
             "D#m": 6, "A#m": 7, "Dm": -1, "Gm": -2, "Cm": -3, "Fm": -4,
             "Bbm": -5, "Ebm": -6, "Abm": -7}
    if ks in major:
        return major[ks]
    if ks in minor:
        return minor[ks]
    return 0


def _measure_xml(number: int, bar_start: float, beats_per_bar: float,
                 events: list[tuple[float, int, float, int]], div: int,
                 fifths: int, *, first: bool, num: int, den: int,
                 bpm: float, beats: int,
                 harmonies: list[tuple[float, str]] | None = None) -> str:
    """一个小节。小节内按起点切分，空隙补休止符，和弦符号挂在对应拍点上。"""
    head = [f'<measure number="{number}">']
    if first:
        head.append(
            f"<attributes><divisions>{div}</divisions>"
            f"<key><fifths>{fifths}</fifths></key>"
            f"<time><beats>{num}</beats><beat-type>{den}</beat-type></time>"
            f"<clef><sign>G</sign><line>2</line></clef></attributes>")
        # 速度记号不写进 MusicXML：Verovio 的速度符号用的是 SMuFL 字体里的音符字形，
        # 本机没有该字体时会被渲染成黑方块。速度改由 PDF 页眉用普通文字印出来
        # （见 render_score_pdf 的 header 参数）。

    bar_end = bar_start + beats_per_bar
    inside = [e for e in events if bar_start - 1e-6 <= e[0] < bar_end - 1e-6]
    inside.sort()

    # 本小节内的和弦符号，按拍点排序，随游标推进逐个吐出
    pending = sorted((pos, lab) for pos, lab in (harmonies or [])
                     if bar_start - 1e-6 <= pos < bar_end - 1e-6)
    hi = 0

    def flush_harmony(upto: float) -> str:
        nonlocal hi
        out = []
        while hi < len(pending) and pending[hi][0] <= upto + 1e-6:
            out.append(_harmony_xml(pending[hi][1], fifths))
            hi += 1
        return "".join(out)

    cursor = bar_start
    body: list[str] = []
    # 同一时刻的音合成一个和弦
    i = 0
    while i < len(inside):
        start = inside[i][0]
        group = []
        while i < len(inside) and abs(inside[i][0] - start) < 1e-6:
            group.append(inside[i])
            i += 1
        body.append(flush_harmony(start))
        gap = start - cursor
        if gap > 1e-6:
            body.append(_rest_xml(gap, div))
            cursor = start
        dur = max(group[0][2], 0.03125)
        # 不让一个音跨出小节（谱面表达需要，超出部分截断到小节末）
        dur = min(dur, bar_end - cursor)
        dur = max(dur, 0.03125)
        body.append(_chord_xml([g[1] for g in group], dur, int(group[0][3]),
                                div, fifths))
        cursor += dur

    body.append(flush_harmony(bar_end))
    tail = bar_end - cursor
    if tail > 1e-6:
        body.append(_rest_xml(tail, div))
    head.append("".join(body))
    head.append("</measure>")
    return "".join(head)


# 和弦标记 → MusicXML <kind> 标准枚举值
_CHORD_KINDS = {
    "": "major", "m": "minor", "7": "dominant", "maj7": "major-seventh",
    "m7": "minor-seventh", "dim": "diminished", "dim7": "diminished-seventh",
    "m7b5": "half-diminished", "sus4": "suspended-fourth",
    "sus2": "suspended-second", "6": "major-sixth", "m6": "minor-sixth",
    "aug": "augmented", "5": "power",
}


def _split_root(label: str) -> tuple[str, str]:
    """"Bbm7" -> ("Bb", "m7")；"C#sus2" -> ("C#", "sus2")。"""
    text = str(label or "C").strip()
    i = 1
    while i < len(text) and text[i] in "#b":
        i += 1
    return text[:i], text[i:]


def _harmony_xml(label: str, fifths: int) -> str:
    """和弦标签 → MusicXML harmony 元素（MuseScore / Verovio 都认）。"""
    root, suffix = _split_root(label)
    if not root:
        return ""
    step, alter = _split_spelling(root)
    kind = _CHORD_KINDS.get(suffix.lower(), "major")
    alter_xml = f"<root-alter>{alter}</root-alter>" if alter else ""
    return (f"<harmony><root><root-step>{step}</root-step>{alter_xml}</root>"
            f"<kind>{kind}</kind></harmony>")


def _chords_from_project(data: dict) -> list[tuple[float, str]]:
    """从工程音符估和弦，转成（拍位置, 标签）。估不出来返回空列表。"""
    try:
        from server import chords as chords_mod
        from server import chords2
    except Exception:  # noqa: BLE001
        return []
    harmonic = {"钢琴", "吉他", "其他", "贝斯", "弦乐"}
    notes: list[dict] = []
    for tr in data.get("tracks") or []:
        if tr.get("richDataJson"):
            continue
        if str(tr.get("name") or "") not in harmonic:
            continue
        for n in tr.get("notes") or []:
            notes.append({"pitch": int(n["pitch"]),
                          "start": float(n.get("start", 0)),
                          "dur": float(n.get("dur", 0.25))})
    if len(notes) < 40:
        return []
    stored = str(data.get("keySignature") or "C").strip()
    if stored in ("", "C"):
        est = chords_mod.estimate_key(notes)
        key_name = est["tonic"] + ("m" if est["mode"] == "minor" else "")
        fifths = est["fifths"]
    else:
        key_name, fifths = stored, None
    events = chords2.estimate_chords(notes, key_name, fifths,
                                     smooth=0.2, min_score=0.3)
    return [(e["startTick"] / 480.0, e["label"]) for e in events]


def _rest_xml(quarters: float, div: int) -> str:
    ticks = max(1, int(round(quarters * div)))
    return (f'<note><rest/><duration>{ticks}</duration>'
            f"<type>{_duration_to_type(quarters)}</type></note>")


def _chord_xml(pitches: list[int], quarters: float, vel: int,
               div: int, fifths: int) -> str:
    ticks = max(1, int(round(quarters * div)))
    out = []
    for k, midi in enumerate(sorted(set(pitches))):
        step, alter = _pitch_name_for(midi, fifths)
        octave = midi // 12 - 1
        chord_flag = "<chord/>" if k else ""
        alter_xml = f"<alter>{alter}</alter>" if alter else ""
        out.append(
            f"<note>{chord_flag}<pitch><step>{step}</step>{alter_xml}"
            f"<octave>{octave}</octave></pitch>"
            f"<duration>{ticks}</duration>"
            f"<type>{_duration_to_type(quarters)}</type>"
            f"<velocity>{max(1, min(127, vel))}</velocity></note>")
    return "".join(out)


# ---------------------------------------------------------------- MusicXML → SVG / PDF
_ZERO_FONT = re.compile(r'(<text\b[^>]*?)\bfont-size="0px"')


def _fix_svg_text(svg: str) -> str:
    """Verovio 把 <text> 的外层字号写成 0px，真实字号在内层 tspan。

    svglib（SVG→PDF 的矢量转换）会照字面取 0，结果整段文字渲染成实心黑块。
    这里把外层字号补成内层字号，文字才能正常显示。
    """
    def repl(m: re.Match) -> str:
        seg_end = svg.find("</text>", m.end())
        seg = svg[m.end():seg_end] if seg_end > 0 else ""
        inner = re.search(r'font-size="([\d.]+)px"', seg)
        size = inner.group(1) if inner else "12"
        return f'{m.group(1)} font-size="{size}px"'
    return _ZERO_FONT.sub(repl, svg)


def _verovio_resource_path() -> str:
    """Verovio 的字形数据（Bravura.xml 等）在包目录里。

    以服务方式启动时工作目录不是包目录，Verovio 的默认相对路径会找不到字体，
    直接报「Bravura font could not be loaded」导致排版失败，所以这里显式指定。
    """
    import verovio

    cand = Path(verovio.__file__).resolve().parent
    for sub in (cand, cand / "data"):
        if (sub / "Bravura.xml").is_file():
            return str(sub)
    return ""


def render_score_svg(xml: str, scale: int = 40, page_width: int = 2100) -> list[str]:
    """Verovio 排版，返回每页 SVG 字符串。"""
    import verovio

    tk = verovio.toolkit()
    opts = {
        "pageWidth": page_width,
        "pageHeight": 2970,
        "scale": scale,
        "adjustPageHeight": True,
        "adjustPageWidth": False,
        "footer": "none",
        "header": "none",
        "svgViewBox": True,
        "svgCss": "text{font-family:serif;fill:#000;}",
    }
    tk.setOptions(opts)
    # 资源目录必须在 loadData 之前用 setResourcePath 设定：
    # 走 setOptions 的 resourcePath 会被 Verovio 判为「不支持的选项」，字体就加载不到。
    rp = _verovio_resource_path()
    if rp:
        tk.setResourcePath(rp)
    if not tk.loadData(xml):
        raise RuntimeError("Verovio 无法解析这段 MusicXML")
    pages = tk.getPageCount()
    if pages <= 0:
        raise RuntimeError("Verovio 排版结果为空")
    return [_fix_svg_text(tk.renderToSVG(i)) for i in range(1, pages + 1)]


_SVG_DIM = re.compile(r'<svg[^>]*?width="([\d.]+)px"[^>]*?height="([\d.]+)px"', re.S)


def _svg_size(svg: str) -> tuple[float, float]:
    m = _SVG_DIM.search(svg)
    if m:
        return float(m.group(1)), float(m.group(2))
    vb = re.search(r'viewBox="([\d.\-]+) ([\d.\-]+) ([\d.]+) ([\d.]+)"', svg)
    if vb:
        return float(vb.group(3)), float(vb.group(4))
    return 595.0, 842.0


def _svg_to_png(svg: str, dpi: float = 300.0) -> bytes:
    """SVG → PNG，用 resvg（Rust 写的渲染器，SMuFL 音符字形和文字都能正确画出）。

    为什么不用 svglib：Verovio 输出的谱面符号是 <use> 引用的路径，
    文字则是 font-size 写在内外两层的 <text>；svglib 会把外层 0px 当真实字号，
    结果谱号、拍号、速度记号全变成黑方块。resvg 按浏览器规则渲染，没有这个问题。
    """
    import resvg_py

    return bytes(resvg_py.svg_to_bytes(
        svg_string=svg, background="#ffffff", dpi=dpi, skip_system_fonts=False))


_CJK_FONT = "Helvetica"
_CJK_REGISTERED = False


def _register_cjk_font() -> str:
    """注册一个能写中文的字体给 PDF 页眉用。找不到就退回 Helvetica。"""
    global _CJK_FONT, _CJK_REGISTERED
    if _CJK_REGISTERED:
        return _CJK_FONT
    _CJK_REGISTERED = True
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    candidates = [
        (r"C:\Windows\Fonts\Deng.ttf", "LingpuCJK"),
        (r"C:\Windows\Fonts\simhei.ttf", "LingpuCJK"),
    ]
    for path, alias in candidates:
        try:
            if Path(path).is_file():
                pdfmetrics.registerFont(TTFont(alias, path))
                _CJK_FONT = alias
                break
        except Exception:  # noqa: BLE001
            continue
    return _CJK_FONT


def render_score_pdf(xml: str, out_path: str | Path, scale: int = 40,
                     dpi: float = 300.0, title: str = "",
                     bpm: float | None = None, key_name: str = "") -> Path:
    """Verovio 排版 → SVG → PDF。

    每页 SVG 用 resvg 渲染成 300 DPI 位图，再按 A4 纵向装订成 PDF。
    选择位图路线的实测原因写在 _svg_to_png 的注释里：矢量路线会把文字画成黑块。
    页眉用普通文字印标题 / 速度 / 调号——Verovio 的 SMuFL 音符字形本机缺字体，
    放在页眉里用系统字体画才不会变成方块。
    """
    import io as _io

    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    _register_cjk_font()

    svgs = render_score_svg(xml, scale=scale)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    pw, ph = 595.28, 841.89  # A4 点
    c = canvas.Canvas(str(out_path), pagesize=(pw, ph))
    for idx, svg in enumerate(svgs, start=1):
        png = _svg_to_png(svg, dpi=dpi)
        img = ImageReader(_io.BytesIO(png))
        iw, ih = img.getSize()
        top = ph - 46
        k = min((pw - 36) / iw, (top - 28) / ih)
        w, h = iw * k, ih * k
        c.drawImage(img, (pw - w) / 2, top - h, width=w, height=h)

        if title:
            c.setFont(_CJK_FONT, 12)
            c.drawString(24, ph - 24, title[:60])
        meta = []
        if bpm:
            meta.append(f"BPM {int(round(bpm))}")
        if key_name:
            meta.append(f"Key {key_name}")
        meta.append(f"p.{idx}/{len(svgs)}")
        c.setFont("Helvetica", 8)
        c.drawRightString(pw - 24, ph - 24, "  ".join(meta))
        c.showPage()
    c.save()
    return out_path
