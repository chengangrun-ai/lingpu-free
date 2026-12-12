import { useEffect, useRef, useState, useCallback } from 'react'
import { synth, isBlackKey, noteName } from './rollEngine.js'
import {
  buildFallingNotes, judge, summarize, DIFFICULTY, KEY_MAP, KEY_LAYOUT,
} from './practice.js'

const LANE_W_MIN = 22

export default function Practice({ data }) {
  const canvasRef = useRef(null)
  const [running, setRunning] = useState(false)
  const [difficulty, setDifficulty] = useState('normal')
  const [stats, setStats] = useState(null)
  const [live, setLive] = useState({ combo: 0, maxCombo: 0, score: 0, counts: { PERFECT: 0, GOOD: 0, OK: 0, MISS: 0 } })
  const [result, setResult] = useState(null)
  const [useAllTracks, setUseAllTracks] = useState(false)

  const stateRef = useRef({
    notes: [],
    minPitch: 48,
    maxPitch: 72,
    speed: 300,
    startTime: 0,
    raf: 0,
    results: [],
    combo: 0,
    maxCombo: 0,
    score: 0,
    counts: { PERFECT: 0, GOOD: 0, OK: 0, MISS: 0 },
    activeKeys: new Set(),
    lastJudges: [],
    finished: false,
  })

  // 初始化音符
  useEffect(() => {
    if (!data) return
    const built = buildFallingNotes(data, { trackIndex: useAllTracks ? undefined : 0 })
    const st = stateRef.current
    st.notes = built.notes.map((n) => ({ ...n, hit: false, judged: null }))
    st.minPitch = built.minPitch
    st.maxPitch = built.maxPitch
    st.results = []
    st.combo = 0
    st.maxCombo = 0
    st.score = 0
    st.counts = { PERFECT: 0, GOOD: 0, OK: 0, MISS: 0 }
    st.finished = false
    setStats({
      total: st.notes.length,
      bpm: built.bpm,
      duration: Math.round(built.durationSec),
      range: `${noteName(built.minPitch)} - ${noteName(built.maxPitch)}`,
    })
    setResult(null)
    setLive({ combo: 0, maxCombo: 0, score: 0, counts: { PERFECT: 0, GOOD: 0, OK: 0, MISS: 0 } })
    setRunning(false)
    draw()
  }, [data, useAllTracks, difficulty])

  // 绘制
  const draw = useCallback(() => {
    const cv = canvasRef.current
    if (!cv) return
    const st = stateRef.current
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

    // 背景
    const grad = ctx.createLinearGradient(0, 0, 0, h)
    grad.addColorStop(0, '#0d1016')
    grad.addColorStop(0.7, '#12161f')
    grad.addColorStop(1, '#1a2030')
    ctx.fillStyle = grad
    ctx.fillRect(0, 0, w, h)

    const hitY = h - 150           // 判定线位置
    const laneTop = 30
    const pitchCount = st.maxPitch - st.minPitch + 1
    const laneW = Math.max(LANE_W_MIN, (w - 40) / pitchCount)
    const offsetX = (w - laneW * pitchCount) / 2

    const now = running ? (performance.now() - st.startTime) / 1000 : 0
    const lookAhead = st.speed / 100   // 屏幕能看到未来几秒

    // 泳道
    for (let i = 0; i < pitchCount; i++) {
      const pitch = st.minPitch + i
      const x = offsetX + i * laneW
      const black = isBlackKey(pitch)
      ctx.fillStyle = black ? 'rgba(255,255,255,0.02)' : 'rgba(255,255,255,0.05)'
      ctx.fillRect(x, laneTop, laneW - 1, hitY - laneTop)
      if (pitch % 12 === 0) {
        ctx.fillStyle = 'rgba(88,104,175,0.12)'
        ctx.fillRect(x, laneTop, laneW - 1, hitY - laneTop)
      }
      // 泳道标签
      ctx.fillStyle = 'rgba(255,255,255,0.28)'
      ctx.font = '9px -apple-system, sans-serif'
      ctx.textAlign = 'center'
      if (pitch % 12 === 0) {
        ctx.fillText(noteName(pitch), x + laneW / 2, hitY + 16)
      }
    }

    // 判定线
    ctx.fillStyle = 'rgba(250,250,252,0.95)'
    ctx.fillRect(0, hitY, w, 2.5)
    ctx.fillStyle = 'rgba(88,104,175,0.35)'
    ctx.fillRect(0, hitY + 3, w, 22)

    // 下落音符
    for (const n of st.notes) {
      if (n.hit || n.judged === 'MISS') continue
      const dt = n.startSec - now
      if (dt > lookAhead || dt < -0.4) continue
      const y = hitY - (dt / lookAhead) * (hitY - laneTop)
      const x = offsetX + (n.pitch - st.minPitch) * laneW
      const noteH = Math.max(10, (n.durSec / lookAhead) * (hitY - laneTop))
      // 颜色按音高
      const hue = ((n.pitch % 12) / 12) * 300 + 20
      ctx.fillStyle = `hsl(${hue}, 62%, 58%)`
      roundRect(ctx, x + 2, y - noteH, laneW - 5, noteH, 3)
      ctx.fill()
      ctx.fillStyle = 'rgba(255,255,255,0.28)'
      ctx.fillRect(x + 3, y - noteH, 2, noteH)
    }

    // 按下的键高亮
    for (const pitch of st.activeKeys) {
      if (pitch < st.minPitch || pitch > st.maxPitch) continue
      const x = offsetX + (pitch - st.minPitch) * laneW
      ctx.fillStyle = 'rgba(120,200,255,0.35)'
      ctx.fillRect(x, hitY - (hitY - laneTop), laneW - 1, hitY - laneTop)
    }

    // 判定文字
    const nowMs = performance.now()
    for (const j of st.lastJudges) {
      const age = (nowMs - j.t) / 1000
      if (age > 0.7) continue
      const alpha = Math.max(0, 1 - age / 0.7)
      ctx.globalAlpha = alpha
      ctx.fillStyle = j.color
      ctx.font = `bold ${22 + age * 6}px -apple-system, sans-serif`
      ctx.textAlign = 'center'
      ctx.fillText(j.label, w / 2, hitY - 90 - age * 26)
      ctx.globalAlpha = 1
    }
    st.lastJudges = st.lastJudges.filter((j) => nowMs - j.t < 700)

    // 底部键盘
    drawBottomKeyboard(ctx, w, h, hitY + 30, st)
  }, [running])

  function drawBottomKeyboard(ctx, w, h, top, st) {
    const kbH = h - top - 14
    if (kbH <= 10) return
    const whites = []
    for (let p = st.minPitch; p <= st.maxPitch; p++) if (!isBlackKey(p)) whites.push(p)
    if (whites.length === 0) return
    const kw = w / whites.length

    // 白键
    whites.forEach((p, i) => {
      const x = i * kw
      const active = st.activeKeys.has(p)
      ctx.fillStyle = active ? '#b9c4ff' : '#f4f4f2'
      ctx.fillRect(x + 0.5, top, kw - 1, kbH)
      ctx.strokeStyle = 'rgba(0,0,0,.22)'
      ctx.lineWidth = 1
      ctx.strokeRect(x + 0.5, top, kw - 1, kbH)
      // 键位提示
      const k = Object.entries(KEY_MAP).find(([, m]) => m === p)?.[0]
      if (k) {
        ctx.fillStyle = active ? '#2b3a7a' : 'rgba(0,0,0,.35)'
        ctx.font = '700 10px -apple-system, sans-serif'
        ctx.textAlign = 'center'
        ctx.fillText(k.toUpperCase(), x + kw / 2, top + kbH - 7)
      }
    })

    // 黑键
    for (let p = st.minPitch; p <= st.maxPitch; p++) {
      if (!isBlackKey(p)) continue
      const leftWhite = whites.filter((wp) => wp < p && !isBlackKey(wp)).length
      const x = leftWhite * kw - kw * 0.3
      const bw = kw * 0.6
      const bh = kbH * 0.62
      const active = st.activeKeys.has(p)
      ctx.fillStyle = active ? '#5a6bd0' : '#1c2030'
      ctx.fillRect(x, top, bw, bh)
      ctx.strokeStyle = 'rgba(0,0,0,.4)'
      ctx.strokeRect(x, top, bw, bh)
      const k = Object.entries(KEY_MAP).find(([, m]) => m === p)?.[0]
      if (k) {
        ctx.fillStyle = active ? '#fff' : 'rgba(255,255,255,.5)'
        ctx.font = '700 9px -apple-system, sans-serif'
        ctx.textAlign = 'center'
        ctx.fillText(k.toUpperCase(), x + bw / 2, bh + top - 5)
      }
    }
  }

  // 主循环
  useEffect(() => {
    if (!running) {
      cancelAnimationFrame(stateRef.current.raf)
      return
    }
    const st = stateRef.current
    const tick = () => {
      const now = (performance.now() - st.startTime) / 1000
      const lookAhead = st.speed / 100

      // 漏掉的音符判 MISS
      for (const n of st.notes) {
        if (!n.hit && n.judged !== 'MISS' && now - n.startSec > 0.30) {
          n.judged = 'MISS'
          st.results.push('MISS')
          st.counts.MISS++
          st.combo = 0
          st.lastJudges.push({ label: 'MISS', color: '#c0392b', t: performance.now() })
        }
      }
      setLive({
        combo: st.combo,
        maxCombo: st.maxCombo,
        score: st.score,
        counts: { ...st.counts },
        progress: st.notes.length ? st.results.length / st.notes.length : 0,
      })

      // 结束判定
      const last = st.notes.length ? st.notes[st.notes.length - 1].startSec : 0
      if (now > last + 1.2 && st.results.length >= st.notes.length) {
        finish()
        return
      }
      if (now > last + 2.5) {
        finish()
        return
      }

      draw()
      st.raf = requestAnimationFrame(tick)
    }
    st.raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(st.raf)
  }, [running, draw])

  // 键盘事件
  useEffect(() => {
    function onDown(e) {
      if (!running) return
      if (e.repeat) return
      const k = e.key.toLowerCase()
      const midi = KEY_MAP[k]
      if (midi == null) return
      e.preventDefault()
      const st = stateRef.current
      st.activeKeys.add(midi)
      synth.resume()
      synth.playNote(midi, undefined, 0.28, 90)
      // 找最近的未命中音符
      const now = (performance.now() - st.startTime) / 1000
      let best = null
      let bestDt = Infinity
      for (const n of st.notes) {
        if (n.hit || n.judged === 'MISS') continue
        if (n.pitch !== midi) continue
        const dt = Math.abs(n.startSec - now)
        if (dt < bestDt) { bestDt = dt; best = n }
      }
      if (best) {
        const j = judge(now, best.startSec)
        best.hit = true
        best.judged = j
        st.results.push(j)
        st.counts[j]++
        if (j === 'MISS') {
          st.combo = 0
        } else {
          st.combo++
          st.maxCombo = Math.max(st.maxCombo, st.combo)
        }
        st.score += Math.round(({ PERFECT: 100, GOOD: 60, OK: 30, MISS: 0 }[j] || 0) * (1 + st.combo * 0.01))
        st.lastJudges.push({ label: j, color: j === 'PERFECT' ? '#10a166' : j === 'GOOD' ? '#5868af' : '#c98209', t: performance.now() })
      }
    }
    function onUp(e) {
      const k = e.key.toLowerCase()
      const midi = KEY_MAP[k]
      if (midi != null) stateRef.current.activeKeys.delete(midi)
    }
    window.addEventListener('keydown', onDown)
    window.addEventListener('keyup', onUp)
    return () => {
      window.removeEventListener('keydown', onDown)
      window.removeEventListener('keyup', onUp)
    }
  }, [running])

  function start() {
    const st = stateRef.current
    synth.resume()
    st.startTime = performance.now() + 1200   // 1.2 秒预备
    st.results = []
    st.combo = 0
    st.maxCombo = 0
    st.score = 0
    st.counts = { PERFECT: 0, GOOD: 0, OK: 0, MISS: 0 }
    st.lastJudges = []
    for (const n of st.notes) { n.hit = false; n.judged = null }
    setResult(null)
    setRunning(true)
  }

  function finish() {
    const st = stateRef.current
    cancelAnimationFrame(st.raf)
    setRunning(false)
    const sum = summarize(st.results)
    setResult(sum)
    // 补上没演奏的音符算 MISS
  }

  useEffect(() => {
    function onResize() { draw() }
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [draw])

  const diff = DIFFICULTY[difficulty]

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', background: '#0d1016' }}>
      {/* 控制条 */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 10, padding: '8px 16px',
        background: '#161a24', borderBottom: '1px solid rgba(255,255,255,.08)', flexShrink: 0,
      }}>
        {!running ? (
          <button
            className="btn btn-primary btn-sm"
            onClick={start}
            disabled={!stats || stats.total === 0}
          >
            ▶ 开始练琴
          </button>
        ) : (
          <button className="btn btn-sm" style={{ background: '#c0392b', color: '#fff' }} onClick={finish}>
            ■ 停止
          </button>
        )}

        <span style={{ color: 'rgba(255,255,255,.45)', fontSize: 12 }}>难度</span>
        <select
          className="select"
          style={{ width: 90, background: '#1e2331', color: '#e8eaf0', border: '1px solid rgba(255,255,255,.12)' }}
          value={difficulty}
          onChange={(e) => setDifficulty(e.target.value)}
          disabled={running}
        >
          {Object.entries(DIFFICULTY).map(([k, v]) => (
            <option key={k} value={k}>{v.label}</option>
          ))}
        </select>

        <label style={{ display: 'flex', alignItems: 'center', gap: 5, color: 'rgba(255,255,255,.6)', fontSize: 12 }}>
          <input type="checkbox" checked={useAllTracks} onChange={(e) => setUseAllTracks(e.target.checked)} disabled={running} />
          全部轨道
        </label>

        <div style={{ flex: 1 }} />

        {running && (
          <>
            <div style={{ textAlign: 'right', color: '#fff' }}>
              <div style={{ fontSize: 22, fontWeight: 700, fontVariantNumeric: 'tabular-nums', lineHeight: 1 }}>
                {live.score}
              </div>
              <div style={{ fontSize: 10, color: 'rgba(255,255,255,.4)' }}>分数</div>
            </div>
            <div style={{ textAlign: 'right', color: live.combo > 10 ? '#f7c948' : '#fff', marginLeft: 14 }}>
              <div style={{ fontSize: 22, fontWeight: 700, fontVariantNumeric: 'tabular-nums', lineHeight: 1 }}>
                {live.combo}
              </div>
              <div style={{ fontSize: 10, color: 'rgba(255,255,255,.4)' }}>连击</div>
            </div>
          </>
        )}

        {stats && (
          <span style={{ color: 'rgba(255,255,255,.35)', fontSize: 11, marginLeft: 12 }}>
            {stats.total} 音符 · {stats.bpm} BPM · {stats.range}
          </span>
        )}
      </div>

      {/* 画布 */}
      <div style={{ flex: 1, position: 'relative', minHeight: 0 }}>
        <canvas ref={canvasRef} style={{ display: 'block' }} />

        {/* 结算面板 */}
        {result && (
          <div style={{
            position: 'absolute', inset: 0, display: 'grid', placeItems: 'center',
            background: 'rgba(9,11,16,.88)', backdropFilter: 'blur(6px)',
          }}>
            <div style={{
              background: '#171c28', borderRadius: 16, padding: 32, minWidth: 340,
              border: '1px solid rgba(255,255,255,.1)', textAlign: 'center',
            }}>
              <div style={{ fontSize: 13, letterSpacing: 2, color: 'rgba(255,255,255,.4)', marginBottom: 8 }}>
                练习完成
              </div>
              <div style={{ fontSize: 44, fontWeight: 700, color: '#fff', lineHeight: 1, marginBottom: 10 }}>
                {result.score}
              </div>
              <div style={{ fontSize: 13, color: 'rgba(255,255,255,.5)', marginBottom: 18 }}>
                准确率 {result.accuracy}% · 最大连击 {result.maxCombo}
              </div>
              <div style={{ display: 'flex', justifyContent: 'center', gap: 18, marginBottom: 20 }}>
                {['PERFECT', 'GOOD', 'OK', 'MISS'].map((k) => (
                  <div key={k}>
                    <div style={{ fontSize: 18, fontWeight: 600, color: k === 'MISS' ? '#c0392b' : '#fff' }}>
                      {result.counts[k] || 0}
                    </div>
                    <div style={{ fontSize: 9, color: 'rgba(255,255,255,.35)', letterSpacing: 1 }}>{k}</div>
                  </div>
                ))}
              </div>
              <button className="btn btn-primary" onClick={start}>再来一次</button>
            </div>
          </div>
        )}

        {/* 未开始提示 */}
        {!running && !result && (
          <div style={{
            position: 'absolute', inset: 0, display: 'grid', placeItems: 'center',
            pointerEvents: 'none',
          }}>
            <div style={{ textAlign: 'center', color: 'rgba(255,255,255,.4)' }}>
              <div style={{ fontSize: 15, marginBottom: 8 }}>点击「开始练琴」</div>
              <div style={{ fontSize: 12 }}>
                音符会从上方落下，到判定线时按键盘演奏
              </div>
              <div style={{ fontSize: 11, marginTop: 14, fontFamily: 'monospace' }}>
                低八度 Z S X D C V G B H N J M　·　高八度 Q 2 W 3 E R 5 T 6 Y 7 U
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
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
