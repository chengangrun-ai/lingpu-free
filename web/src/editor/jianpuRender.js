/**
 * 简谱渲染器（Numbered Musical Notation）
 * 参照原版 lingpu 的符号规则实现：
 *  - 数字 1-7 表示音级，0 表示休止
 *  - 上加点 = 高八度，下加点 = 低八度
 *  - 下划线 = 减时线（1条=八分，2条=十六分）
 *  - 右侧点 = 附点
 *  - 横线 - = 延长一拍
 *  - 调号写在开头 1=C
 */

const DEGREE = ['1', '2', '3', '4', '5', '6', '7']
const SEMITONE_TO_DEGREE = { 0: 0, 2: 1, 4: 2, 5: 3, 7: 4, 9: 5, 11: 6 }
const SHARP_NAMES = { 1: '#1', 3: '#2', 6: '#4', 8: '#5', 10: '#6' }

/** 计算调号主音（C 调 = 0） */
const KEY_TONIC = {
  C: 0, 'C#': 1, Db: 1, D: 2, 'D#': 3, Eb: 3, E: 4, F: 5,
  'F#': 6, Gb: 6, G: 7, 'G#': 8, Ab: 8, A: 9, 'A#': 10, Bb: 10, B: 11,
}

/** 把 MIDI 音高转成简谱音级信息 */
export function pitchToJianpu(pitch, tonicPc = 0) {
  const rel = (pitch - tonicPc + 120) % 12
  // 找到最接近的调内音
  let deg = SEMITONE_TO_DEGREE[rel]
  let accidental = ''
  let octaveInKey = 0
  if (deg === undefined) {
    // 不在调内，用升降号表示
    const alt = SHARP_NAMES[rel]
    if (alt) {
      deg = SEMITONE_TO_DEGREE[(rel - 1 + 12) % 12]
      accidental = '#'
    } else {
      deg = 0
      accidental = ''
    }
  }
  // 计算八度：以中央 C 所在八度为基准
  const absOctave = Math.floor(pitch / 12) - 1
  const tonicOctave = Math.floor((tonicPc === 0 ? 60 : 60 + tonicPc) / 12) - 1
  octaveInKey = absOctave - tonicOctave
  // 如果音级在调内靠后（如 7），实际音高可能落在同一八度
  if (deg !== undefined && tonicPc !== 0) {
    // 简化处理：用相对主音的半音跨度算八度
    const span = pitch - (60 + tonicPc)
    octaveInKey = Math.floor(span / 12)
  }
  return {
    degree: deg === undefined ? null : DEGREE[deg],
    accidental,
    octave: octaveInKey,
    isRest: false,
  }
}

/** 时值（四分音符倍数）→ 减时线条数 */
function durToUnderlines(dur) {
  if (dur >= 1.99) return 0
  if (dur >= 0.99) return 0
  if (dur >= 0.74) return 0   // 附点八分
  if (dur >= 0.49) return 1   // 八分
  if (dur >= 0.24) return 2   // 十六分
  if (dur >= 0.12) return 3   // 三十二分
  return 3
}

/** 是否附点 */
function isDotted(dur) {
  const base = [0.75, 0.375, 0.1875, 1.5, 3]
  return base.some((b) => Math.abs(dur - b) < 0.02)
}

/**
 * 生成简谱布局数据
 * @returns [{ measure, items: [{ degree, accidental, octave, dur, underlines, dotted, tie, x, y, w }] }]
 */
export function layoutJianpu(data, opts = {}) {
  const beats = parseInt((data.timeSignature || '4/4').split('/')[0]) || 4
  const keyName = (data.keySignature || 'C').replace('m', '')
  const tonicPc = KEY_TONIC[keyName] ?? 0

  // 只用第一条有音符的轨道（简谱一般只显示旋律）
  const track = (data.tracks || []).find((t) => t.notes && t.notes.length > 0)
  if (!track) return { measures: [], keyName, beats }

  // 量化到 0.25
  const notes = track.notes.map((n) => ({
    ...n,
    start: Math.round(n.start * 4) / 4,
    dur: Math.max(0.25, Math.round(n.dur * 4) / 4),
  })).sort((a, b) => a.start - b.start)

  const totalQuarters = Math.max(...notes.map((n) => n.start + n.dur), beats)
  const barCount = Math.max(1, Math.ceil(totalQuarters / beats))

  const measures = []
  for (let b = 0; b < barCount; b++) {
    const barStart = b * beats
    const barEnd = barStart + beats
    const inBar = notes.filter((n) => n.start >= barStart - 1e-6 && n.start < barEnd - 1e-6)

    const items = []
    let cursor = barStart
    for (const n of inBar) {
      // 空隙加休止
      while (n.start - cursor > 0.24) {
        const gap = n.start - cursor
        const rdur = gap >= 1 ? Math.floor(gap) : Math.max(0.25, Math.round(gap * 4) / 4)
        items.push(makeItem(null, rdur, true))
        cursor += rdur
      }
      const jp = pitchToJianpu(n.pitch, tonicPc)
      // 长音用延音线表示：先写一个音，后面补 "-"
      if (n.dur > 1) {
        items.push(makeItem(jp, 1, false))
        let extra = n.dur - 1
        while (extra > 0.24) {
          const dash = Math.min(1, extra)
          items.push({ type: 'dash', dur: dash })
          extra -= dash
        }
      } else {
        items.push(makeItem(jp, n.dur, false))
      }
      cursor = n.start + n.dur
    }
    const remain = barEnd - cursor
    if (remain > 0.24) {
      let left = remain
      while (left > 0.24) {
        const rdur = left >= 1 ? 1 : Math.max(0.25, Math.round(left * 4) / 4)
        items.push(makeItem(null, rdur, true))
        left -= rdur
      }
    }
    // 全空的小节补一个全休止
    if (items.length === 0) {
      for (let i = 0; i < beats; i++) items.push(makeItem(null, 1, true))
    }
    measures.push({ number: b + 1, items })
  }

  return { measures, keyName, beats }
}

function makeItem(jp, dur, isRest) {
  const d = Math.max(0.25, dur)
  return {
    type: 'note',
    degree: isRest || !jp ? '0' : jp.degree,
    accidental: isRest || !jp ? '' : jp.accidental,
    octave: isRest || !jp ? 0 : jp.octave,
    dur: d,
    underlines: durToUnderlines(d),
    dotted: isDotted(d),
    isRest,
  }
}

/**
 * SVG 简谱渲染
 */
export function renderJianpuSvg(data, opts = {}) {
  const { measures, keyName, beats } = layoutJianpu(data, opts)
  const font = opts.fontSize ?? 26
  const rowH = opts.rowHeight ?? 76
  const numW = opts.numWidth ?? 42
  const barPad = opts.barPadding ?? 16
  const left = opts.paddingLeft ?? 24
  const top = opts.paddingTop ?? 30
  const maxPerRow = opts.measuresPerRow ?? 4

  const rows = []
  for (let i = 0; i < measures.length; i += maxPerRow) {
    rows.push(measures.slice(i, i + maxPerRow))
  }

  const width = opts.width ?? 1100
  const height = top + rows.length * rowH + 40

  const out = []
  out.push(`<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" style="background:#fff;font-family:'Times New Roman',serif">`)

  // 标题行：1=C  4/4
  out.push(`<text x="${left}" y="${top - 2}" font-size="${font * 0.72}" fill="#333">1=${keyName}　${beats}/4</text>`)

  let y = top + 10
  for (const row of rows) {
    const items = row.flatMap((m) => m.items)
    // 计算本行总宽度（按音符数平均分配）
    const slotW = Math.min(numW, (width - left * 2 - barPad * row.length) / Math.max(1, items.length))
    let x = left

    for (let mi = 0; mi < row.length; mi++) {
      const m = row[mi]
      for (const it of m.items) {
        if (it.type === 'dash') {
          out.push(`<text x="${x + slotW / 2}" y="${y}" font-size="${font}" fill="#111" text-anchor="middle">-</text>`)
          x += slotW
          continue
        }
        const cx = x + slotW / 2
        const isRest = it.isRest
        const g = isRest ? '0' : it.degree

        // 主数字
        out.push(`<text x="${cx}" y="${y}" font-size="${font}" fill="${isRest ? '#555' : '#111'}" text-anchor="middle">${g}</text>`)

        // 升号在前
        if (it.accidental === '#') {
          out.push(`<text x="${cx - slotW * 0.32}" y="${y - 2}" font-size="${font * 0.55}" fill="#111" text-anchor="middle">♯</text>`)
        }

        // 八度点（在数字正上方/正下方，紧贴）
        if (it.octave > 0) {
          for (let k = 0; k < Math.min(it.octave, 2); k++) {
            out.push(`<circle cx="${cx}" cy="${y - font * 0.72 - k * 7}" r="2.3" fill="#111"/>`)
          }
        } else if (it.octave < 0) {
          for (let k = 0; k < Math.min(-it.octave, 2); k++) {
            out.push(`<circle cx="${cx}" cy="${y + 7 + k * 7}" r="2.3" fill="#111"/>`)
          }
        }

        // 附点（数字右下）
        if (it.dotted) {
          out.push(`<circle cx="${cx + slotW * 0.30}" cy="${y - font * 0.18}" r="2.5" fill="#111"/>`)
        }

        // 减时线（数字正下方，居中）
        const uW = slotW * 0.34
        for (let u = 0; u < it.underlines; u++) {
          const ly = y + 6 + u * 5
          out.push(`<line x1="${cx - uW}" y1="${ly}" x2="${cx + uW}" y2="${ly}" stroke="#111" stroke-width="1.5"/>`)
        }

        x += slotW
      }
      // 小节线
      if (mi < row.length - 1) {
        out.push(`<line x1="${x + barPad / 2}" y1="${y - font * 0.92}" x2="${x + barPad / 2}" y2="${y + 16}" stroke="#333" stroke-width="1.3"/>`)
      }
      x += barPad
    }
    // 行末终止线
    out.push(`<line x1="${x}" y1="${y - font * 0.92}" x2="${x}" y2="${y + 16}" stroke="#333" stroke-width="2.6"/>`)
    out.push(`<line x1="${x + 4.5}" y1="${y - font * 0.92}" x2="${x + 4.5}" y2="${y + 16}" stroke="#333" stroke-width="1.2"/>`)

    // 小节号（行首左上）
    out.push(`<text x="${left - 6}" y="${y - font * 1.15}" font-size="10" fill="#aaa" text-anchor="end">${row[0].number}</text>`)

    y += rowH
  }

  out.push('</svg>')
  return out.join('\n')
}
