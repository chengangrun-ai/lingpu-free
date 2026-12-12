import { useEffect, useRef, useState, useCallback } from 'react'
import { synth, isBlackKey, noteName } from './rollEngine.js'

/**
 * 乐器面板：钢琴 / 吉他 / 贝斯 / 鼓
 * 点左侧乐器名切换。可以点键试听，也可以跟着谱子播放时高亮对应音。
 */
const INSTRUMENTS = [
  { id: 'piano', label: '钢琴', icon: '🎹', range: [36, 96], program: 0 },
  { id: 'guitar', label: '吉他', icon: '🎸', range: [40, 88], program: 24 },
  { id: 'bass', label: '贝斯', icon: '🎵', range: [28, 60], program: 32 },
  { id: 'drum', label: '鼓', icon: '🥁', range: [35, 59], program: 0 },
]

const DRUM_NAMES = {
  35: '底鼓2', 36: '底鼓', 37: '边击', 38: '军鼓', 39: '拍手',
  40: '军鼓2', 41: '落地嗵低', 42: '闭镲', 43: '落地嗵高',
  44: '踩镲', 45: '落地嗵中', 46: '开镲', 47: '中嗵低', 48: '中嗵高',
  49: '吊镲', 50: '高嗵', 51: '叮叮镲', 52: '中国镲', 53: '铃鼓',
  54: '铃鼓2', 55: '小鼓', 56: '牛铃', 57: '吊镲2', 58: '振动鼓', 59: '振动鼓2',
}

export default function InstrumentPanel({ data, activeTrackIndex = 0 }) {
  const [inst, setInst] = useState('piano')
  const [active, setActive] = useState(new Set())
  const [label, setLabel] = useState('')
  const canvasRef = useRef(null)
  const playingRef = useRef(new Set())

  const cur = INSTRUMENTS.find((i) => i.id === inst) || INSTRUMENTS[0]

  // 从工程里找当前轨道的音符，标记出"谱子上有的音"
  const trackNotes = (() => {
    const tracks = data?.tracks || []
    const byPitch = new Map()
    for (const tr of tracks) {
      for (const n of tr.notes || []) {
        if (!byPitch.has(n.pitch)) byPitch.set(n.pitch, [])
        byPitch.get(n.pitch).push({ start: n.start, dur: n.dur, track: tr.name })
      }
    }
    return byPitch
  })()

  const draw = useCallback(() => {
    const cv = canvasRef.current
    if (!cv) return
    const dpr = window.devicePixelRatio || 1
    const w = cv.parentElement.clientWidth
    const h = cv.parentElement.clientHeight
    if (cv.width !== Math.floor(w * dpr) || cv.height !== Math.floor(h * dpr)) {
      cv.width = Math.floor(w * dpr)
      cv.height = Math.floor(h * dpr)
      cv.style.width = w + 'px'
      cv.style.height = h + 'px'
    }
    const ctx = cv.getContext('2d')
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, w, h)

    const [lo, hi] = cur.range

    if (inst === 'drum') {
      drawDrumPads(ctx, w, h, lo, hi, active, trackNotes)
    } else {
      drawKeyboard(ctx, w, h, lo, hi, active, trackNotes, cur)
    }
  }, [inst, active, trackNotes, cur])

  useEffect(() => {
    draw()
  }, [draw])

  useEffect(() => {
    const onResize = () => draw()
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [draw])

  function hitTest(e) {
    const cv = canvasRef.current
    const r = cv.getBoundingClientRect()
    const x = e.clientX - r.left
    const y = e.clientY - r.top
    const w = r.width
    const h = r.height
    const [lo, hi] = cur.range

    if (inst === 'drum') {
      const cols = 6
      const rows = Math.ceil((hi - lo + 1) / cols)
      const cw = w / cols
      const ch = h / rows
      const col = Math.floor(x / cw)
      const row = Math.floor(y / ch)
      const idx = row * cols + col
      const pitch = lo + idx
      if (pitch > hi) return null
      return pitch
    }

    // 键盘命中
    const whites = []
    for (let p = lo; p <= hi; p++) if (!isBlackKey(p)) whites.push(p)
    const kw = w / whites.length
    // 先测黑键
    for (let p = lo; p <= hi; p++) {
      if (!isBlackKey(p)) continue
      const leftWhite = whites.filter((wp) => wp < p).length
      const bx = leftWhite * kw - kw * 0.3
      const bw = kw * 0.6
      const bh = h * 0.62
      if (x >= bx && x <= bx + bw && y >= 0 && y <= bh) return p
    }
    // 白键
    for (let i = 0; i < whites.length; i++) {
      const bx = i * kw
      if (x >= bx && x <= bx + kw) return whites[i]
    }
    return null
  }

  function onDown(e) {
    const pitch = hitTest(e)
    if (pitch == null) return
    setActive((s) => new Set(s).add(pitch))
    if (inst === 'drum') {
      synth.resume()
      synth.playDrum(pitch)
      setLabel(DRUM_NAMES[pitch] || `打击 ${pitch}`)
    } else {
      synth.resume()
      synth.playNote(pitch, undefined, 0.6, 100,
        inst === 'bass' ? 'sawtooth' : inst === 'guitar' ? 'square' : 'triangle')
      setLabel(noteName(pitch))
    }
  }

  function onUp(e) {
    setActive(new Set())
  }

  return (
    <div style={{
      display: 'flex', height: 220, background: 'var(--bg-elev)',
      borderTop: '1px solid var(--line)', flexShrink: 0,
    }}>
      {/* 左侧乐器列表 */}
      <div style={{
        width: 108, borderRight: '1px solid var(--line)',
        display: 'flex', flexDirection: 'column', padding: 6, gap: 3,
      }}>
        {INSTRUMENTS.map((i) => (
          <button
            key={i.id}
            onClick={() => { setInst(i.id); setActive(new Set()) }}
            className="btn btn-sm"
            style={{
              justifyContent: 'flex-start',
              background: inst === i.id ? 'var(--brand-soft)' : 'transparent',
              color: inst === i.id ? 'var(--brand)' : 'var(--fg-sub)',
              fontWeight: inst === i.id ? 600 : 400,
              border: inst === i.id ? '1px solid rgba(88,104,175,.3)' : '1px solid transparent',
            }}
          >
            <span style={{ marginRight: 6 }}>{i.icon}</span>{i.label}
          </button>
        ))}
        <div className="spacer" />
        <div style={{
          fontSize: 11, color: 'var(--fg-mute)', textAlign: 'center',
          padding: '4px 0', minHeight: 22, fontFamily: 'var(--mono)',
        }}>
          {label || '点键试听'}
        </div>
      </div>

      {/* 右侧键盘/鼓垫 */}
      <div style={{ flex: 1, position: 'relative', minWidth: 0 }}>
        <canvas
          ref={canvasRef}
          style={{ display: 'block', cursor: inst === 'drum' ? 'pointer' : 'pointer' }}
          onMouseDown={onDown}
          onMouseUp={onUp}
          onMouseLeave={onUp}
        />
      </div>
    </div>
  )
}

function drawKeyboard(ctx, w, h, lo, hi, active, trackNotes, cur) {
  const whites = []
  for (let p = lo; p <= hi; p++) if (!isBlackKey(p)) whites.push(p)
  const kw = w / whites.length

  // 白键
  whites.forEach((p, i) => {
    const x = i * kw
    const isActive = active.has(p)
    const inScore = trackNotes.has(p)
    ctx.fillStyle = isActive ? '#a9b6f5' : inScore ? '#eef1fb' : '#fafaf8'
    ctx.fillRect(x + 0.5, 0, kw - 1, h)
    ctx.strokeStyle = 'rgba(0,0,0,.2)'
    ctx.lineWidth = 1
    ctx.strokeRect(x + 0.5, 0, kw - 1, h)

    // 谱子有就标小圆点
    if (inScore && !isActive) {
      ctx.fillStyle = 'rgba(88,104,175,.55)'
      ctx.beginPath()
      ctx.arc(x + kw / 2, h - 16, 3, 0, Math.PI * 2)
      ctx.fill()
    }

    // C 音标注
    if (p % 12 === 0 && kw > 16) {
      ctx.fillStyle = isActive ? '#2b3a7a' : 'rgba(0,0,0,.35)'
      ctx.font = '10px -apple-system, sans-serif'
      ctx.textAlign = 'center'
      ctx.fillText(noteName(p), x + kw / 2, h - 5)
    }
  })

  // 黑键
  for (let p = lo; p <= hi; p++) {
    if (!isBlackKey(p)) continue
    const leftWhite = whites.filter((wp) => wp < p).length
    const x = leftWhite * kw - kw * 0.3
    const bw = kw * 0.6
    const bh = h * 0.62
    const isActive = active.has(p)
    const inScore = trackNotes.has(p)
    ctx.fillStyle = isActive ? '#5a6bd0' : inScore ? '#3a3f52' : '#1c2030'
    ctx.fillRect(x, 0, bw, bh)
    ctx.strokeStyle = 'rgba(0,0,0,.4)'
    ctx.strokeRect(x, 0, bw, bh)
    if (inScore && !isActive) {
      ctx.fillStyle = 'rgba(140,160,240,.8)'
      ctx.beginPath()
      ctx.arc(x + bw / 2, bh - 10, 2.5, 0, Math.PI * 2)
      ctx.fill()
    }
  }
}

function drawDrumPads(ctx, w, h, lo, hi, active, trackNotes) {
  const cols = 6
  const count = hi - lo + 1
  const rows = Math.ceil(count / cols)
  const cw = w / cols
  const ch = h / rows

  const COLORS = ['#e07a5f', '#81b29a', '#f2cc8f', '#8ea7e9', '#c9ada7', '#a8dadc']

  for (let i = 0; i < count; i++) {
    const pitch = lo + i
    const col = i % cols
    const row = Math.floor(i / cols)
    const x = col * cw
    const y = row * ch
    const isActive = active.has(pitch)
    const inScore = trackNotes.has(pitch)
    const baseColor = COLORS[i % COLORS.length]

    ctx.fillStyle = isActive ? baseColor : inScore ? baseColor + '33' : 'rgba(0,0,0,.05)'
    roundRect(ctx, x + 3, y + 3, cw - 6, ch - 6, 7)
    ctx.fill()
    ctx.strokeStyle = isActive ? baseColor : 'rgba(0,0,0,.1)'
    ctx.lineWidth = isActive ? 2 : 1
    ctx.stroke()

    ctx.fillStyle = isActive ? '#fff' : inScore ? '#333' : 'rgba(0,0,0,.35)'
    ctx.font = `${Math.min(12, ch * 0.3)}px -apple-system, sans-serif`
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText(DRUM_NAMES[pitch] || String(pitch), x + cw / 2, y + ch / 2)
  }
}

function roundRect(ctx, x, y, w, h, r) {
  const rr = Math.min(r, w / 2, h / 2)
  ctx.beginPath()
  ctx.moveTo(x + rr, y)
  ctx.lineTo(x + w - rr, y)
  ctx.quadraticCurveTo(x + w, y, x + w, y + rr)
  ctx.lineTo(x + w, y + h - rr)
  ctx.quadraticCurveTo(x + w, y + h, x + w - rr, y + h)
  ctx.lineTo(x + rr, y + h)
  ctx.quadraticCurveTo(x, y + h, x, y + h - rr)
  ctx.lineTo(x, y + rr)
  ctx.quadraticCurveTo(x, y, x + rr, y)
  ctx.closePath()
}
