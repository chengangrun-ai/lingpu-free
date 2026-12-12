import { useEffect, useState } from 'react'
import { getToolkit, projectToMusicXml } from './scoreRender.js'

/**
 * 六线谱（吉他 TAB）视图
 *
 * 实现方式：直接生成带 TAB 谱表的 MusicXML，交给 verovio 排版。
 * （原版 lingpu 用 alphaTab，但 alphaTab 在本机离线环境下因 XHR 探测报
 *  "You are offline" 卡住，改用 verovio 更稳，且和五线谱同引擎、风格统一。）
 *
 * MusicXML 里表达 TAB：
 *   <clef><sign>TAB</sign><line>5</line></clef>
 *   <staff-details><staff-lines>6</staff-lines>
 *     <staff-tuning line="1"><tuning-step>E</tuning-step><tuning-octave>4</tuning-octave></staff-tuning>
 *     ...
 *   </staff-details>
 *   每个音加 <notations><technical><string>N</string><fret>M</fret></technical></notations>
 */

// 标准吉他定弦（从高音弦到低音弦）：E4 B3 G3 D3 A2 E2
const GUITAR_TUNING = [64, 59, 55, 50, 45, 40]

/** 把一个音高映射到 (弦号, 品格) —— 弦号 1 = 最细的高音弦 */
function pitchToFretString(pitch) {
  // 遍历每根弦，找品味在 0..19 之间的最低把位
  let best = null
  for (let s = 0; s < GUITAR_TUNING.length; s++) {
    const open = GUITAR_TUNING[s]
    const fret = pitch - open
    if (fret >= 0 && fret <= 19) {
      // 优先品位小的（低把位更好弹）
      if (!best || fret < best.fret) {
        best = { string: s + 1, fret }
      }
    }
  }
  return best
}

function esc(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
}

const STEP = ['C', 'C', 'D', 'D', 'E', 'F', 'F', 'G', 'G', 'A', 'A', 'B']
const ALTER = [0, 1, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0]
function pitchStep(p) { return STEP[((p % 12) + 12) % 12] }
function pitchAlter(p) { const a = ALTER[((p % 12) + 12) % 12]; return a ? `<alter>${a}</alter>` : '' }
function pitchOctave(p) { return Math.floor(p / 12) - 1 }

function durToType(q) {
  const map = [[4, 'whole'], [3, 'half'], [2, 'half'], [1.5, 'quarter'], [1, 'quarter'],
    [0.75, 'eighth'], [0.5, 'eighth'], [0.375, '16th'], [0.25, '16th'], [0.125, '32nd']]
  for (const [b, t] of map) if (q >= b - 0.02) return t
  return '32nd'
}

/** 生成带 TAB 谱的 MusicXML */
export function projectToTabMusicXml(data, opts = {}) {
  const TICKS = 480
  const bpm = Math.round(data.bpm || 120)
  const [beats, beatUnit] = (data.timeSignature || '4/4').split('/').map(Number)
  const barLenQ = (beats * 4) / beatUnit

  // 取音符最多的前两条轨道（TAB 一般展示吉他/贝斯）
  const tracks = (data.tracks || [])
    .filter((t) => t.notes && t.notes.length)
    .slice(0, 2)

  if (tracks.length === 0) throw new Error('没有音符')

  let totalQ = 0
  for (const tr of tracks) {
    for (const n of tr.notes) totalQ = Math.max(totalQ, n.start + n.dur)
  }
  const barCount = Math.max(1, Math.ceil(totalQ / barLenQ))

  const partList = []
  const parts = []

  tracks.forEach((tr, ti) => {
    const pid = `P${ti + 1}`
    const isBass = /bass|贝斯/i.test(tr.name || '') || (tr.instrument >= 32 && tr.instrument < 40)
    const tuning = isBass ? [43, 38, 33, 28] : GUITAR_TUNING
    const lineCount = tuning.length

    partList.push(
      `<score-part id="${pid}"><part-name>${esc(tr.name || 'Guitar')}</part-name>` +
      `<score-instrument id="${pid}-I1"><instrument-name>${esc(isBass ? 'Electric Bass' : 'Acoustic Guitar')}</instrument-name></score-instrument>` +
      `<midi-instrument id="${pid}-I1"><midi-channel>${ti + 1}</midi-channel><midi-program>${isBass ? 33 : 25}</midi-program></midi-instrument>` +
      `</score-part>`
    )

    // 按小节分组
    const bars = Array.from({ length: barCount }, () => [])
    for (const n of tr.notes) {
      const b = Math.floor(n.start / barLenQ)
      if (b >= 0 && b < barCount) bars[b].push(n)
    }

    const measures = bars.map((barNotes, bi) => {
      const barStart = bi * barLenQ
      const barEnd = barStart + barLenQ
      const groups = new Map()
      for (const n of barNotes) {
        const k = Math.round(n.start * 1000)
        if (!groups.has(k)) groups.set(k, [])
        groups.get(k).push(n)
      }
      const sorted = [...groups.entries()].sort((a, b) => a[0] - b[0])

      let body = ''
      let cursor = barStart
      for (const [, grp] of sorted) {
        const s = Math.max(barStart, grp[0].start)
        const e = Math.min(barEnd, grp[0].start + Math.max(grp[0].dur, 0.125))
        const durQ = Math.max(0.0625, e - s)
        if (s > cursor + 1e-6) {
          body += restXml(s - cursor, TICKS)
        }
        // 和弦：同位置多个音
        const sortedPitches = grp.map((n) => n.pitch).sort((a, b) => b - a)
        const type = durToType(durQ)
        const dur = Math.round(durQ * TICKS)
        sortedPitches.forEach((pitch, idx) => {
          const fs = pitchToFretString(pitch)
          body += '<note>'
          if (idx > 0) body += '<chord/>'
          body += `<pitch><step>${pitchStep(pitch)}</step>${pitchAlter(pitch)}<octave>${pitchOctave(pitch)}</octave></pitch>`
          body += `<duration>${dur}</duration><type>${type}</type>`
          body += `<notations><technical>`
          if (fs) {
            body += `<string>${fs.string}</string><fret>${fs.fret}</fret>`
          }
          body += `</technical></notations>`
          body += '</note>'
        })
        cursor = s + durQ
      }
      if (cursor < barEnd - 1e-6) body += restXml(barEnd - cursor, TICKS)

      let attrs = ''
      if (bi === 0) {
        attrs = `<attributes><divisions>${TICKS}</divisions>`
        attrs += `<key><fifths>0</fifths></key>`
        attrs += `<time><beats>${beats}</beats><beat-type>${beatUnit}</beat-type></time>`
        attrs += `<clef><sign>TAB</sign><line>${lineCount}</line></clef>`
        attrs += `<staff-details><staff-lines>${lineCount}</staff-lines>`
        tuning.forEach((openPitch, i) => {
          attrs += `<staff-tuning line="${i + 1}"><tuning-step>${pitchStep(openPitch)}</tuning-step>` +
            `${pitchAlter(openPitch).replace('alter', 'tuning-alter')}<tuning-octave>${pitchOctave(openPitch)}</tuning-octave></staff-tuning>`
        })
        attrs += `</staff-details></attributes>`
        if (ti === 0) {
          attrs += `<direction placement="above"><direction-type><metronome>` +
            `<beat-unit>quarter</beat-unit><per-minute>${bpm}</per-minute>` +
            `</metronome></direction-type><sound tempo="${bpm}"/></direction>`
        }
      }

      return `<measure number="${bi + 1}">${attrs}${body}</measure>`
    }).join('')

    parts.push(`<part id="${pid}">${measures}</part>`)
  })

  return `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">
<score-partwise version="4.0">
<work><work-title>${esc(opts.title || data.title || 'TAB')}</work-title></work>
<identification><encoding><software>Lingpu-Free</software></encoding></identification>
<part-list>${partList.join('')}</part-list>
${parts.join('')}
</score-partwise>`
}

function restXml(q, TICKS) {
  let out = ''
  let remain = q
  const seq = [[4, 'whole'], [2, 'half'], [1.5, 'quarter'], [1, 'quarter'], [0.5, 'eighth'], [0.25, '16th']]
  let guard = 0
  while (remain > 0.02 && guard++ < 32) {
    let picked = null
    for (const [b, t] of seq) if (remain >= b - 0.02) { picked = [b, t]; break }
    if (!picked) { out += `<note><rest/><duration>${Math.max(1, Math.round(remain * TICKS))}</duration><type>32nd</type></note>`; break }
    out += `<note><rest/><duration>${Math.round(picked[0] * TICKS)}</duration><type>${picked[1]}</type></note>`
    remain -= picked[0]
  }
  return out
}

export default function TabView({ data }) {
  const [svg, setSvg] = useState(null)
  const [err, setErr] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!data) return
    let alive = true
    setLoading(true)
    setErr('')
    ;(async () => {
      try {
        const tk = await getToolkit()
        const xml = projectToTabMusicXml(data)
        tk.setOptions({
          scale: 40,
          pageWidth: 2400,
          pageHeight: 59000,
          adjustPageHeight: true,
          breaks: 'auto',
          footer: 'none',
          header: 'none',
          svgViewBox: true,
          svgHtml5: true,
          spacingStaff: 12,
        })
        const ok = tk.loadData(xml)
        if (!ok) throw new Error('TAB 谱解析失败')
        const pages = tk.getPageCount()
        const out = []
        for (let i = 1; i <= pages; i++) out.push(tk.renderToSVG(i))
        if (alive) setSvg(out.join('\n'))
      } catch (e) {
        if (alive) setErr('六线谱生成失败：' + e.message)
      } finally {
        if (alive) setLoading(false)
      }
    })()
    return () => { alive = false }
  }, [data])

  if (loading) {
    return <div className="empty"><div className="empty-title">正在生成六线谱…</div></div>
  }
  if (err) {
    return <div className="alert alert-err">{err}</div>
  }
  return (
    <div
      style={{
        background: '#fff', padding: 24, borderRadius: 8,
        boxShadow: '0 1px 4px rgba(0,0,0,.06)', display: 'inline-block', minWidth: '100%',
      }}
      dangerouslySetInnerHTML={{ __html: svg || '<p style="color:#999">没有可显示的音符</p>' }}
    />
  )
}
