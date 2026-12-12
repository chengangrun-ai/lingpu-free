import createVerovioModule from 'verovio/wasm'
import { VerovioToolkit } from 'verovio/esm'

let toolkitPromise = null

/** 懒加载 verovio 工具包（WASM，约 7MB，首次加载有点慢） */
export function getToolkit() {
  if (!toolkitPromise) {
    toolkitPromise = createVerovioModule().then((mod) => {
      const tk = new VerovioToolkit(mod)
      return tk
    })
  }
  return toolkitPromise
}

/**
 * 把工程数据转成 MusicXML
 * 这里直接生成 MusicXML 字符串，交给 verovio 排版
 */
export function projectToMusicXml(rawData, opts = {}) {
  // 先量化，否则 OMR 出来的浮点时间会生成海量碎休止符
  const grid = opts.quantize ?? 0.25
  const data = {
    ...rawData,
    tracks: (rawData.tracks || []).map((t) => ({
      ...t,
      notes: dedupeNotes(quantizeNotes(t.notes || [], grid)),
    })),
  }
  const bpm = Math.round(data.bpm || 120)
  const [beats, beatUnit] = (data.timeSignature || '4/4').split('/').map(Number)
  // MusicXML divisions：一个四分音符被切成多少份。480 是通用好值。
  const divisions = 480
  const TICKS_PER_QUARTER = 480
  // 拍数 → tick 的倍数：拍号分子 beats 表示每小节几个"拍单位"，
  // 而 project 里的 note.start/dur 都用"四分音符倍"作单位（1 = 1个四分音符）
  const barLenQuarter = (beats * 4) / beatUnit   // 每小节有多少个四分音符
  const qToTick = (q) => Math.round(q * TICKS_PER_QUARTER)

  // 计算总长度（单位：四分音符）
  let totalQuarters = 0
  for (const tr of data.tracks || []) {
    for (const n of tr.notes || []) {
      totalQuarters = Math.max(totalQuarters, n.start + n.dur)
    }
  }
  if (totalQuarters <= 0) totalQuarters = barLenQuarter * 4
  const totalBars = Math.max(1, Math.ceil(totalQuarters / barLenQuarter))

  const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

  const parts = []
  const partList = []
  const tracks = (data.tracks || []).filter((t) => t.notes && t.notes.length > 0)

  if (tracks.length === 0) {
    throw new Error('工程里没有音符，无法排版')
  }

  tracks.forEach((tr, ti) => {
    const pid = 'P' + (ti + 1)
    const inst = Number(tr.instrument ?? 0)
    partList.push(
      `    <score-part id="${pid}">` +
      `<part-name>${esc(tr.name || 'Track ' + (ti + 1))}</part-name>` +
      `<score-instrument id="${pid}-I1"><instrument-name>${esc(tr.name || 'Instrument')}</instrument-name></score-instrument>` +
      `<midi-instrument id="${pid}-I1"><midi-channel>${(ti % 16) + 1}</midi-channel><midi-program>${inst + 1}</midi-program><volume>80</volume><pan>0</pan></midi-instrument>` +
      `</score-part>`
    )

    // 按小节分组
    const bars = Array.from({ length: totalBars }, () => [])
    for (const n of tr.notes) {
      const barIdx = Math.floor(n.start / barLenQuarter)
      if (barIdx < 0 || barIdx >= totalBars) continue
      bars[barIdx].push(n)
    }

    const measures = bars.map((notesInBar, bi) => {
      const barStartQ = bi * barLenQuarter
      const barEndQ = barStartQ + barLenQuarter
      // 同时开始的音符合并成和弦
      const groups = new Map()
      for (const n of notesInBar) {
        const key = Math.round(n.start * 1000)
        if (!groups.has(key)) groups.set(key, [])
        groups.get(key).push(n)
      }
      const sorted = [...groups.entries()].sort((a, b) => a[0] - b[0])

      let body = ''
      let cursorQ = barStartQ
      for (const [, group] of sorted) {
        const startQ = Math.max(barStartQ, group[0].start)
        const endQ = Math.min(barEndQ, group[0].start + Math.max(group[0].dur, 0.125))
        const durQ = Math.max(0.0625, endQ - startQ)

        // 空隙用休止符补
        if (startQ > cursorQ + 1e-6) {
          body += restXml(startQ - cursorQ, qToTick, TICKS_PER_QUARTER)
        }

        const pitches = group.map((n) => n.pitch).sort((a, b) => a - b)
        body += chordXml(pitches, durQ, qToTick, TICKS_PER_QUARTER)
        cursorQ = startQ + durQ
      }
      if (cursorQ < barEndQ - 1e-6) {
        body += restXml(barEndQ - cursorQ, qToTick, TICKS_PER_QUARTER)
      }

      const isFirst = bi === 0
      const clefSign = inst >= 32 && inst < 40 ? 'F' : 'G'
      const clefLine = inst >= 32 && inst < 40 ? 4 : 2
      let attrs = ''
      if (isFirst) {
        attrs =
          `<attributes>` +
          `<divisions>${divisions}</divisions>` +
          `<key><fifths>0</fifths></key>` +
          `<time><beats>${beats}</beats><beat-type>${beatUnit}</beat-type></time>` +
          (ti === 0 ? `<clef><sign>${clefSign}</sign><line>${clefLine}</line></clef>` : `<clef><sign>${clefSign}</sign><line>${clefLine}</line></clef>`) +
          `</attributes>`
        if (ti === 0) {
          attrs += `<direction placement="above"><direction-type>` +
            `<metronome><beat-unit>quarter</beat-unit><per-minute>${bpm}</per-minute></metronome>` +
            `</direction-type><sound tempo="${bpm}"/></direction>`
        }
      }

      return `      <measure number="${bi + 1}">${attrs}${body}</measure>`
    }).join('\n')

    parts.push(`    <part id="${pid}">\n${measures}\n    </part>`)
  })

  return `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">
<score-partwise version="4.0">
  <work><work-title>${esc(opts.title || data.title || '未命名')}</work-title></work>
  <identification><encoding><software>Lingpu-Free</software><encoding-date>${new Date().toISOString().slice(0, 10)}</encoding-date></encoding></identification>
  <part-list>
${partList.join('\n')}
  </part-list>
${parts.join('\n')}
</score-partwise>`
}

/** 一个位置上的多个音 → MusicXML 和弦 */
function chordXml(pitches, durQ, qToTick, TPQ) {
  const dur = qToTick(durQ)
  const typeName = durToType(durQ)
  const dot = isDotted(durQ)
  if (pitches.length === 1) {
    return `<note><pitch><step>${pitchStep(pitches[0])}</step>${pitchAlter(pitches[0])}<octave>${pitchOctave(pitches[0])}</octave></pitch>` +
      `<duration>${dur}</duration><type>${typeName}</type>${dot ? '<dot/>' : ''}</note>`
  }
  let out = ''
  // 第一个音是主音（不带 chord 标记）
  const p0 = pitches[0]
  out += `<note><pitch><step>${pitchStep(p0)}</step>${pitchAlter(p0)}<octave>${pitchOctave(p0)}</octave></pitch>` +
    `<duration>${dur}</duration><type>${typeName}</type>${dot ? '<dot/>' : ''}</note>`
  for (let i = 1; i < pitches.length; i++) {
    const p = pitches[i]
    out += `<note><chord/><pitch><step>${pitchStep(p)}</step>${pitchAlter(p)}<octave>${pitchOctave(p)}</octave></pitch>` +
      `<duration>${dur}</duration><type>${typeName}</type>${dot ? '<dot/>' : ''}</note>`
  }
  return out
}

function isDotted(q) {
  const base = [4, 3, 2, 1.5, 1, 0.75, 0.5, 0.375, 0.25, 0.1875, 0.125]
  return base.some((b) => Math.abs(q - b * 1.5) < 0.01)
}

function durToType(quarters) {
  const map = [
    [4, 'whole'], [3, 'half'], [2, 'half'], [1.5, 'quarter'],
    [1, 'quarter'], [0.75, 'eighth'], [0.5, 'eighth'],
    [0.375, '16th'], [0.25, '16th'], [0.1875, '32nd'], [0.125, '32nd'],
  ]
  for (const [b, t] of map) if (quarters >= b - 0.02) return t
  return '64th'
}

function pitchStep(p) {
  return ['C', 'C', 'D', 'D', 'E', 'F', 'F', 'G', 'G', 'A', 'A', 'B'][((p % 12) + 12) % 12]
}
function pitchAlter(p) {
  const a = [0, 1, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0][((p % 12) + 12) % 12]
  return a ? `<alter>${a}</alter>` : ''
}
function pitchOctave(p) {
  return Math.floor(p / 12) - 1
}

function restXml(quarters, qToTick, TPQ) {
  let out = ''
  let remain = quarters
  const seq = [[4, 'whole'], [3, 'half'], [2, 'half'], [1.5, 'quarter'], [1, 'quarter'], [0.5, 'eighth'], [0.25, '16th'], [0.125, '32nd']]
  let guard = 0
  while (remain > 0.02 && guard++ < 64) {
    let picked = null
    for (const [b, t] of seq) {
      if (remain >= b - 0.02) { picked = [b, t]; break }
    }
    if (!picked) {
      // 剩余太碎，用一个 64th 吞掉
      out += `<note><rest/><duration>${Math.max(1, qToTick(remain))}</duration><type>64th</type></note>`
      break
    }
    out += `<note><rest/><duration>${qToTick(picked[0])}</duration><type>${picked[1]}</type></note>`
    remain -= picked[0]
  }
  return out
}

/** 节拍量化：把 OMR 出来的连续时间吸附到最近的网格上，避免碎休止符 */
export function quantizeNotes(notes, grid = 0.25) {
  if (!notes || notes.length === 0) return []
  return notes.map((n) => {
    const qStart = Math.round(n.start / grid) * grid
    const qDur = Math.max(grid, Math.round(n.dur / grid) * grid)
    return { ...n, start: Math.max(0, qStart), dur: qDur }
  })
}

/** 把同时开始的音符再合并一次（对齐后可能出现同起点） */
export function dedupeNotes(notes) {
  const map = new Map()
  for (const n of notes) {
    const k = `${Math.round(n.start * 1000)}:${n.pitch}`
    if (!map.has(k) || map.get(k).dur < n.dur) map.set(k, n)
  }
  return [...map.values()].sort((a, b) => a.start - b.start || a.pitch - b.pitch)
}

/** 用 verovio 把 MusicXML 渲染成 SVG 数组 */
export async function renderScore(data, opts = {}) {
  const tk = await getToolkit()
  const xml = projectToMusicXml(data, opts)

  // verovio 限制：pageHeight 最大 60000，pageWidth 也有范围
  const pageWidth = Math.min(Math.max(opts.pageWidth ?? 2100, 800), 6000)
  tk.setOptions({
    scale: opts.scale ?? 40,
    pageWidth,
    pageHeight: 59000,       // ★ 60000 是上限，取 59000 安全
    adjustPageHeight: true,
    breaks: 'auto',
    footer: 'none',
    header: 'none',
    spacingStaff: 10,
    spacingSystem: 8,
    spacingLinear: 0.30,
    svgViewBox: true,
    svgHtml5: true,
    justifyVertically: false,
    pageMarginTop: 20,
    pageMarginBottom: 20,
    pageMarginLeft: 30,
    pageMarginRight: 30,
    ...(opts.verovioOptions || {}),
  })

  const ok = tk.loadData(xml)
  if (!ok) throw new Error('乐谱渲染失败：MusicXML 解析出错')

  const pages = tk.getPageCount()
  const svgs = []
  for (let i = 1; i <= pages; i++) {
    svgs.push(tk.renderToSVG(i))
  }
  return { svgs, pages, xml, toolkit: tk }
}

/** 渲染成单个长条 SVG（连续谱面，适合放进编辑器下方） */
export async function renderScoreContinuous(data, opts = {}) {
  const tk = await getToolkit()
  const xml = projectToMusicXml(data, opts)
  const pageWidth = opts.pageWidth ?? 2100

  tk.setOptions({
    scale: opts.scale ?? 40,
    pageWidth: Math.min(Math.max(opts.pageWidth ?? 2100, 800), 6000),
    pageHeight: 59000,
    adjustPageHeight: true,
    breaks: 'none',          // ★ 不分行分页，全部排成一条
    footer: 'none',
    header: 'none',
    svgViewBox: true,
    svgHtml5: true,
    ...(opts.verovioOptions || {}),
  })

  const ok = tk.loadData(xml)
  if (!ok) throw new Error('乐谱渲染失败：MusicXML 解析出错')
  return { svg: tk.renderToSVG(1), xml, toolkit: tk, pageCount: tk.getPageCount() }
}
