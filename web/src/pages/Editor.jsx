import { useEffect, useRef, useState, useCallback, useMemo } from 'react'
import { useParams, useNavigate, Link } from 'react-router-dom'
import { api, midiNoteName } from '../api.js'
import {
  drawRoll, drawKeyboard, drawRuler, hitTest, pitchToY, yToPitch,
  noteName, isBlackKey, HIGHEST, LOWEST, NOTE_H, BEAT_W, synth,
} from '../editor/rollEngine.js'
import { useHistory } from '../editor/useHistory.js'
import { renderScore } from '../editor/scoreRender.js'
import { renderJianpuSvg } from '../editor/jianpuRender.js'
import Practice from '../editor/Practice.jsx'
import InstrumentPanel from '../editor/InstrumentPanel.jsx'
import TabView from '../editor/TabView.jsx'
import AudioTrack from '../editor/AudioTrack.jsx'

const KEY_H = 60          // 左侧钢琴宽度
const TOOLS = [
  { id: 'select', icon: '⬚', label: '选择' },
  { id: 'draw', icon: '✎', label: '画笔' },
  { id: 'erase', icon: '⌫', label: '橡皮' },
]

const VIEWS = [
  { id: 'roll', label: '钢琴卷帘', icon: '🎹' },
  { id: 'score', label: '乐谱', icon: '🎼' },
  { id: 'jianpu', label: '简谱', icon: '1=' },
  { id: 'tab', label: '六线谱', icon: '🎸' },
  { id: 'practice', label: '练琴模式', icon: '▶' },
]

export default function Editor() {
  const { id } = useParams()
  const nav = useNavigate()

  const [project, setProject] = useState(null)
  const [data, setData, undo, redo, canUndo, canRedo, resetHistory] = useHistory(null)
  const [activeTrack, setActiveTrack] = useState(0)
  const [selected, setSelected] = useState(new Set())
  const [tool, setTool] = useState('select')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState('')
  const [toast, setToast] = useState('')
  const [scroll, setScroll] = useState({ x: 0, y: 0 })
  const [noteH, setNoteH] = useState(NOTE_H)
  const [beatW, setBeatW] = useState(BEAT_W)
  const [playing, setPlaying] = useState(false)
  const [playhead, setPlayhead] = useState(null)
  const [loop, setLoop] = useState({ on: false, start: 0, end: 4 })
  const [drag, setDrag] = useState(null)
  const [selectRect, setSelectRect] = useState(null)
  const [hoverNote, setHoverNote] = useState(null)

  // 视图切换
  const [view, setView] = useState('roll')
  const [scoreSvg, setScoreSvg] = useState(null)
  const [scoreErr, setScoreErr] = useState('')
  const [scoreLoading, setScoreLoading] = useState(false)
  const [jianpuSvg, setJianpuSvg] = useState(null)
  const [showInstruments, setShowInstruments] = useState(false)

  const rollRef = useRef(null)
  const keyRef = useRef(null)
  const rulerRef = useRef(null)
  const wrapRef = useRef(null)
  const rafRef = useRef(0)
  const playRef = useRef({ raf: 0, startTime: 0, startBeat: 0 })

  // ---------- 载入 ----------
  useEffect(() => {
    let alive = true
    ;(async () => {
      try {
        const p = await api.getProject(id)
        if (!alive) return
        setProject(p)
        const d = p.data
        if (!d.tracks || d.tracks.length === 0) {
          d.tracks = [{
            id: 't1', name: '钢琴', instrument: 0, channel: 0,
            muted: false, solo: false, volume: 100, pan: 0, notes: [],
          }]
        }
        setData(d)
        resetHistory(d)
        setActiveTrack(0)
      } catch (e) {
        setErr(e.message)
      } finally {
        if (alive) setLoading(false)
      }
    })()
    return () => { alive = false }
  }, [id, setData, resetHistory])

  // ---------- 绘制 ----------
  const paint = useCallback(() => {
    const roll = rollRef.current
    const keys = keyRef.current
    const ruler = rulerRef.current
    if (!roll || !keys || !ruler || !data) return
    const dpr = window.devicePixelRatio || 1

    for (const cv of [roll, keys, ruler]) {
      const w = cv.parentElement.clientWidth
      const h = cv.parentElement.clientHeight
      if (cv.width !== Math.floor(w * dpr) || cv.height !== Math.floor(h * dpr)) {
        cv.width = Math.floor(w * dpr)
        cv.height = Math.floor(h * dpr)
        cv.style.width = w + 'px'
        cv.style.height = h + 'px'
      }
      cv.getContext('2d').setTransform(dpr, 0, 0, dpr, 0, 0)
    }

    const w = roll.parentElement.clientWidth
    const h = roll.parentElement.clientHeight
    const tsBeats = parseInt((data.timeSignature || '4/4').split('/')[0]) || 4

    drawRoll(roll.getContext('2d'), {
      width: w, height: h, scrollX: scroll.x, scrollY: scroll.y,
      tracks: data.tracks, activeTrack, beatWidth: beatW, noteHeight: noteH,
      selected, timeSigBeats: tsBeats, bpm: data.bpm, tool,
      selectRect, hoverNote, playheadBeat: playhead,
      loopStart: loop.on ? loop.start : null,
      loopEnd: loop.on ? loop.end : null,
    })

    drawKeyboard(keys.getContext('2d'), {
      width: KEY_H, height: h, scrollY: scroll.y, noteHeight: noteH,
    })

    drawRuler(ruler.getContext('2d'), {
      width: w, height: 26, scrollX: scroll.x, beatWidth: beatW,
      timeSigBeats: tsBeats,
    })
  }, [data, scroll, activeTrack, selected, beatW, noteH, tool, selectRect,
      hoverNote, playhead, loop])

  useEffect(() => {
    cancelAnimationFrame(rafRef.current)
    rafRef.current = requestAnimationFrame(paint)
    return () => cancelAnimationFrame(rafRef.current)
  }, [paint])

  useEffect(() => {
    const onResize = () => paint()
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [paint])

  // ---------- 坐标换算 ----------
  function localPos(e) {
    const r = rollRef.current.getBoundingClientRect()
    return { x: e.clientX - r.left, y: e.clientY - r.top }
  }
  function posToBeatPitch(x, y) {
    const beat = (x + scroll.x) / beatW
    const pitch = yToPitch(y + scroll.y)
    return { beat: Math.max(0, beat), pitch: Math.max(LOWEST, Math.min(HIGHEST, pitch)) }
  }

  const activeNotes = data?.tracks?.[activeTrack]?.notes || []

  function noteKey(ti, n) {
    return `${ti}:${n.start.toFixed(4)}:${n.pitch}`
  }

  // ---------- 鼠标交互 ----------
  function onRollDown(e) {
    if (!data) return
    rollRef.current.focus()
    const { x, y } = localPos(e)
    const { beat, pitch } = posToBeatPitch(x, y)

    // 右键：删除
    if (e.button === 2) return

    if (tool === 'erase') {
      const hit = hitTest(activeNotes, x, y, { scrollX: scroll.x, scrollY: scroll.y, beatWidth: beatW, noteHeight: noteH })
      if (hit) {
        const nt = [...activeNotes]
        nt.splice(hit.index, 1)
        commitTrack({ ...data.tracks[activeTrack], notes: nt })
      }
      return
    }

    if (tool === 'draw') {
      const snapped = Math.round(beat * 4) / 4
      const exists = activeNotes.some((n) => n.pitch === pitch && Math.abs(n.start - snapped) < 0.01)
      if (!exists) {
        const nt = [...activeNotes, { pitch, start: snapped, dur: 1, vel: 96 }]
        commitTrack({ ...data.tracks[activeTrack], notes: nt })
        synth.playNote(pitch, undefined, 0.2)
      }
      return
    }

    // 选择工具
    const hit = hitTest(activeNotes, x, y, { scrollX: scroll.x, scrollY: scroll.y, beatWidth: beatW, noteHeight: noteH })
    if (hit) {
      const k = noteKey(activeTrack, hit.note)
      let nextSel = new Set(selected)
      if (e.shiftKey) {
        if (nextSel.has(k)) nextSel.delete(k)
        else nextSel.add(k)
      } else if (!nextSel.has(k)) {
        nextSel = new Set([k])
      }
      setSelected(nextSel)

      const startBeat = hit.note.start
      const startPitch = hit.note.pitch
      const startDur = hit.note.dur
      // 判断是否点在右边缘（改时长）
      const nx = hit.note.start * beatW - scroll.x
      const nw = Math.max(3, hit.note.dur * beatW)
      const onEdge = x > nx + nw - 7

      setDrag({
        mode: onEdge ? 'resize' : 'move',
        note: hit.note,
        origIndex: hit.index,
        startX: x,
        startY: y,
        startBeat,
        startPitch,
        startDur,
        moved: false,
      })
      if (!onEdge) synth.playNote(hit.note.pitch, undefined, 0.15)
    } else {
      if (!e.shiftKey) setSelected(new Set())
      setDrag({ mode: 'select', startX: x, startY: y })
      setSelectRect({ x, y, w: 0, h: 0 })
    }
  }

  function onRollMove(e) {
    if (!data) return
    const { x, y } = localPos(e)

    if (!drag) {
      const hit = hitTest(activeNotes, x, y, { scrollX: scroll.x, scrollY: scroll.y, beatWidth: beatW, noteHeight: noteH })
      setHoverNote(hit ? hit.note : null)
      return
    }

    if (drag.mode === 'select') {
      setSelectRect({
        x: Math.min(drag.startX, x),
        y: Math.min(drag.startY, y),
        w: Math.abs(x - drag.startX),
        h: Math.abs(y - drag.startY),
      })
      return
    }

    if (drag.mode === 'move' || drag.mode === 'resize') {
      const dx = x - drag.startX
      const dy = y - drag.startY
      if (Math.abs(dx) > 2 || Math.abs(dy) > 2) drag.moved = true
      if (!drag.moved) return

      const notes = [...activeNotes]
      const idx = notes.findIndex(
        (n) => n.pitch === drag.note.pitch && Math.abs(n.start - drag.note.start) < 1e-6 && Math.abs(n.dur - drag.note.dur) < 1e-6
      )
      if (idx < 0) return
      const n = { ...notes[idx] }

      if (drag.mode === 'move') {
        const beatDelta = dx / beatW
        const pitchDelta = -Math.round(dy / noteH)
        n.start = Math.max(0, Math.round((drag.startBeat + beatDelta) * 4) / 4)
        n.pitch = Math.max(LOWEST, Math.min(HIGHEST, drag.startPitch + pitchDelta))
      } else {
        const durDelta = dx / beatW
        n.dur = Math.max(0.25, Math.round((drag.startDur + durDelta) * 4) / 4)
      }
      notes[idx] = n
      setData((d) => ({
        ...d,
        tracks: d.tracks.map((t, i) => (i === activeTrack ? { ...t, notes } : t)),
      }))
    }
  }

  function onRollUp() {
    if (drag?.mode === 'select' && selectRect) {
      const nw = Math.max(2, selectRect.w)
      const nh = Math.max(2, selectRect.h)
      const b0 = (selectRect.x + scroll.x) / beatW
      const b1 = (selectRect.x + nw + scroll.x) / beatW
      const p1 = yToPitch(selectRect.y + scroll.y)
      const p0 = yToPitch(selectRect.y + nh + scroll.y)
      const sel = new Set()
      activeNotes.forEach((n) => {
        const nEnd = n.start + n.dur
        if (n.start < b1 && nEnd > b0 && n.pitch <= p1 && n.pitch >= p0) {
          sel.add(noteKey(activeTrack, n))
        }
      })
      if (sel.size) setSelected(sel)
      setSelectRect(null)
    }
    if (drag?.moved && (drag.mode === 'move' || drag.mode === 'resize')) {
      // 已实时更新，这里把当前状态推入历史
      setData((d) => ({ ...d }))
    }
    setDrag(null)
  }

  function onRollDouble(e) {
    const { x, y } = localPos(e)
    const hit = hitTest(activeNotes, x, y, { scrollX: scroll.x, scrollY: scroll.y, beatWidth: beatW, noteHeight: noteH })
    if (hit) {
      const nt = activeNotes.filter((n) => n !== hit.note)
      commitTrack({ ...data.tracks[activeTrack], notes: nt })
    }
  }

  // 右键删除
  function onRollContext(e) {
    e.preventDefault()
    const { x, y } = localPos(e)
    const hit = hitTest(activeNotes, x, y, { scrollX: scroll.x, scrollY: scroll.y, beatWidth: beatW, noteHeight: noteH })
    if (hit) {
      const nt = activeNotes.filter((n) => n !== hit.note)
      commitTrack({ ...data.tracks[activeTrack], notes: nt })
    }
  }

  // ---------- 滚轮 ----------
  function onWheel(e) {
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault()
      const dir = e.deltaY > 0 ? -1 : 1
      setNoteH((h) => Math.max(8, Math.min(26, h + dir * 2)))
      return
    }
    e.preventDefault()
    setScroll((s) => ({
      x: Math.max(0, s.x + (e.shiftKey ? e.deltaY : e.deltaX)),
      y: Math.max(0, s.y + (e.shiftKey ? 0 : e.deltaY)),
    }))
  }

  // ---------- 数据提交 ----------
  function commitTrack(track) {
    setData((d) => ({
      ...d,
      tracks: d.tracks.map((t, i) => (i === activeTrack ? track : t)),
    }))
  }

  // ---------- 键盘 ----------
  useEffect(() => {
    function onKey(e) {
      const tag = document.activeElement?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return

      if ((e.ctrlKey || e.metaKey) && e.key === 'z' && !e.shiftKey) {
        e.preventDefault(); doUndo(); return
      }
      if ((e.ctrlKey || e.metaKey) && (e.key === 'y' || (e.key === 'z' && e.shiftKey))) {
        e.preventDefault(); doRedo(); return
      }
      if ((e.ctrlKey || e.metaKey) && e.key === 's') {
        e.preventDefault(); save(); return
      }
      if (e.key === 'Delete' || e.key === 'Backspace') {
        if (selected.size) { e.preventDefault(); deleteSelected() }
        return
      }
      if (e.key === ' ' || e.code === 'Space') {
        e.preventDefault(); togglePlay()
        return
      }
      if (e.key === '1') setTool('select')
      if (e.key === '2') setTool('draw')
      if (e.key === '3') setTool('erase')
      if (e.key === 'Escape') setSelected(new Set())
      if (e.key === 'a' && (e.ctrlKey || e.metaKey)) {
        e.preventDefault()
        setSelected(new Set(activeNotes.map((n) => noteKey(activeTrack, n))))
      }
      // 上下键移调
      if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
        if (!selected.size) return
        e.preventDefault()
        const delta = e.key === 'ArrowUp' ? 1 : -1
        const nt = activeNotes.map((n) => {
          if (!selected.has(noteKey(activeTrack, n))) return n
          return { ...n, pitch: Math.max(LOWEST, Math.min(HIGHEST, n.pitch + delta)) }
        })
        commitTrack({ ...data.tracks[activeTrack], notes: nt })
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [selected, activeNotes, data, activeTrack])

  function deleteSelected() {
    const nt = activeNotes.filter((n) => !selected.has(noteKey(activeTrack, n)))
    commitTrack({ ...data.tracks[activeTrack], notes: nt })
    setSelected(new Set())
  }

  function doUndo() {
    const prev = undo()
    if (prev) {
      setData(prev, { silent: true })
      setSelected(new Set())
    }
  }
  function doRedo() {
    const next = redo()
    if (next) {
      setData(next, { silent: true })
      setSelected(new Set())
    }
  }

  // ---------- 播放 ----------
  function togglePlay() {
    if (playing) stopPlay()
    else startPlay()
  }

  function startPlay() {
    if (!data) return
    synth.resume()
    const bpm = data.bpm || 120
    const secPerBeat = 60 / bpm
    const startBeat = playhead ?? (loop.on ? loop.start : 0)
    const t0 = synth.ctx.currentTime + 0.05

    const tracksToPlay = data.tracks.filter(
      (t) => !t.muted && (data.tracks.every((x) => !x.solo) || t.solo)
    )
    let endBeat = 0
    for (const t of tracksToPlay) {
      const ch = t.channel ?? 0
      const isDrum = ch === 9
      for (const n of t.notes) {
        if (n.start + n.dur < startBeat) continue
        const when = t0 + (n.start - startBeat) * secPerBeat
        if (when < synth.ctx.currentTime) continue
        if (isDrum) synth.playDrum(n.pitch, when)
        else synth.playNote(n.pitch, when, n.dur * secPerBeat * 0.98, n.vel,
          t.instrument >= 32 && t.instrument < 40 ? 'sawtooth' : 'triangle')
      }
      for (const n of t.notes) endBeat = Math.max(endBeat, n.start + n.dur)
    }

    const stopAt = loop.on ? loop.end : endBeat
    playRef.current = { startTime: performance.now(), startBeat, secPerBeat, stopAt }

    setPlaying(true)
    const tick = () => {
      const { startTime, startBeat: sb, secPerBeat: spb, stopAt: sa } = playRef.current
      const elapsed = (performance.now() - startTime) / 1000
      const beat = sb + elapsed / spb
      if (beat >= sa) {
        if (loop.on) {
          setPlayhead(loop.start)
          startPlay()
          return
        }
        stopPlay()
        return
      }
      setPlayhead(beat)
      playRef.current.raf = requestAnimationFrame(tick)
    }
    playRef.current.raf = requestAnimationFrame(tick)
  }

  function stopPlay() {
    cancelAnimationFrame(playRef.current.raf)
    synth.stopAll()
    setPlaying(false)
    setPlayhead(null)
  }

  // ---------- 保存 ----------
  async function save() {
    if (!data) return
    setSaving(true)
    setErr('')
    try {
      await api.saveProject(id, {
        name: project?.name,
        data,
      })
      setToast('已保存')
      setTimeout(() => setToast(''), 1600)
    } catch (e) {
      setErr(e.message)
    } finally {
      setSaving(false)
    }
  }

  // 自动保存
  useEffect(() => {
    if (!data || !project) return
    const t = setTimeout(() => { save() }, 2500)
    return () => clearTimeout(t)
  }, [data])

  // 切换到乐谱视图时渲染
  useEffect(() => {
    if (view !== 'score' || !data) return
    let alive = true
    setScoreLoading(true)
    setScoreErr('')
    ;(async () => {
      try {
        const r = await renderScore(data, { scale: 40, pageWidth: 1600 })
        if (!alive) return
        setScoreSvg(r.svgs.join('\n'))
      } catch (e) {
        if (alive) setScoreErr(e.message)
      } finally {
        if (alive) setScoreLoading(false)
      }
    })()
    return () => { alive = false }
  }, [view, data])

  // 切换到简谱视图
  useEffect(() => {
    if (view !== 'jianpu' || !data) return
    try {
      const svg = renderJianpuSvg(data, { width: 1200, fontSize: 26, measuresPerRow: 4 })
      setJianpuSvg(svg)
    } catch (e) {
      setJianpuSvg(null)
      setScoreErr(e.message)
    }
  }, [view, data])

  // ---------- 渲染 ----------
  if (loading) {
    return <div className="empty"><div className="empty-title">载入工程…</div></div>
  }
  if (err && !project) {
    return (
      <div className="page">
        <div className="alert alert-err">{err}</div>
        <button className="btn" onClick={() => nav('/')}>返回列表</button>
      </div>
    )
  }
  if (!data) return null

  const tsBeats = parseInt((data.timeSignature || '4/4').split('/')[0]) || 4
  const tr = data.tracks[activeTrack]

  return (
    <div className="editor-shell">
      {/* 工具栏 */}
      <div className="editor-toolbar">
        <Link className="icon-btn" to="/" title="返回列表">←</Link>

        <div className="tool-group">
          <button className="btn btn-sm" onClick={save} disabled={saving}>
            {saving ? '保存中…' : '保存'}
          </button>
          {toast && <span className="small" style={{ color: 'var(--ok)' }}>{toast}</span>}
        </div>

        <div className="tool-group">
          {TOOLS.map((t) => (
            <button
              key={t.id}
              className={'icon-btn' + (tool === t.id ? ' on' : '')}
              onClick={() => setTool(t.id)}
              title={`${t.label} (${TOOLS.indexOf(t) + 1})`}
            >
              {t.icon}
            </button>
          ))}
        </div>

        <div className="tool-group">
          <button className="icon-btn" onClick={doUndo} disabled={!canUndo} title="撤销 Ctrl+Z">↶</button>
          <button className="icon-btn" onClick={doRedo} disabled={!canRedo} title="重做 Ctrl+Y">↷</button>
        </div>

        <div className="tool-group">
          <button
            className={'icon-btn' + (playing ? ' on' : '')}
            onClick={togglePlay}
            title="播放/停止 (空格)"
          >
            {playing ? '⏹' : '▶'}
          </button>
        </div>

        <div className="tool-group">
          <span className="tool-label">BPM</span>
          <input
            className="tool-input"
            type="number"
            min="30"
            max="300"
            value={Math.round(data.bpm)}
            onChange={(e) => {
              const v = Math.max(30, Math.min(300, Number(e.target.value) || 120))
              setData({ ...data, bpm: v })
            }}
          />
        </div>

        <div className="tool-group">
          <span className="tool-label">拍号</span>
          <input
            className="tool-input"
            value={data.timeSignature}
            onChange={(e) => setData({ ...data, timeSignature: e.target.value })}
            style={{ width: 54 }}
          />
        </div>

        <div className="tool-group">
          <span className="tool-label">调</span>
          <input
            className="tool-input"
            value={data.keySignature}
            onChange={(e) => setData({ ...data, keySignature: e.target.value })}
            style={{ width: 46 }}
          />
        </div>

        <div className="tool-group">
          <span className="tool-label">循环</span>
          <button
            className={'icon-btn' + (loop.on ? ' on' : '')}
            onClick={() => setLoop({ ...loop, on: !loop.on })}
            title="循环播放选中的小节范围"
          >🔁</button>
          {loop.on && (
            <>
              <input
                className="tool-input"
                type="number"
                value={loop.start}
                onChange={(e) => setLoop({ ...loop, start: Number(e.target.value) || 0 })}
                style={{ width: 46 }}
              />
              <span className="small muted">-</span>
              <input
                className="tool-input"
                type="number"
                value={loop.end}
                onChange={(e) => setLoop({ ...loop, end: Number(e.target.value) || 4 })}
                style={{ width: 46 }}
              />
            </>
          )}
        </div>

        <div className="tool-group">
          <button
            className="icon-btn"
            onClick={() => setNoteH((h) => Math.max(8, h - 2))}
            title="纵向缩小"
          >−</button>
          <button
            className="icon-btn"
            onClick={() => setNoteH((h) => Math.min(26, h + 2))}
            title="纵向放大"
          >+</button>
        </div>

        <div className="spacer" />

        <div className="tool-group">
          <span className="small muted truncate" style={{ maxWidth: 200 }}>
            {project?.name}
          </span>
        </div>
        <div className="tool-group">
          <a className="btn btn-sm btn-primary" href={api.exportMidiUrl(id)} download>
            导出 MIDI
          </a>
        </div>
      </div>

      {err && <div style={{ padding: '8px 14px' }}><div className="alert alert-err" style={{ margin: 0 }}>{err}</div></div>}

      {/* 视图切换条 */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 6, padding: '6px 14px',
        background: 'var(--bg-elev)', borderBottom: '1px solid var(--line)', flexShrink: 0,
      }}>
        {VIEWS.map((v) => (
          <button
            key={v.id}
            onClick={() => setView(v.id)}
            className="btn btn-sm"
            style={{
              background: view === v.id ? 'var(--brand-soft)' : 'transparent',
              color: view === v.id ? 'var(--brand)' : 'var(--fg-sub)',
              fontWeight: view === v.id ? 600 : 400,
              border: view === v.id ? '1px solid rgba(88,104,175,.3)' : '1px solid transparent',
            }}
          >
            <span style={{ marginRight: 4 }}>{v.icon}</span>
            {v.label}
          </button>
        ))}
        <div className="spacer" />
        {view === 'roll' && (
          <>
            <button
              className={'btn btn-sm' + (showInstruments ? ' btn-primary' : '')}
              onClick={() => setShowInstruments((v) => !v)}
              style={{ marginRight: 8 }}
            >
              🎹 乐器面板
            </button>
            <span className="small muted">点击选音 · Shift+滚轮横移 · Ctrl+滚轮缩放</span>
          </>
        )}
        {view === 'score' && scoreLoading && (
          <span className="small muted">正在排版…</span>
        )}
      </div>

      {/* 乐谱 / 简谱 / 六线谱 视图 */}
      {(view === 'score' || view === 'jianpu' || view === 'tab') && (
        <div style={{ flex: 1, overflow: 'auto', padding: 20, background: '#faf9f6' }}>
          {scoreErr && <div className="alert alert-err">{scoreErr}</div>}
          {view === 'score' && scoreLoading && (
            <div className="empty"><div className="empty-title">正在用 Verovio 排版五线谱…</div></div>
          )}
          {view === 'score' && !scoreLoading && (
            <div
              style={{ background: '#fff', padding: 24, borderRadius: 8, boxShadow: '0 1px 4px rgba(0,0,0,.06)', display: 'inline-block', minWidth: '100%' }}
              dangerouslySetInnerHTML={{ __html: scoreSvg || '<p style="color:#999">没有可显示的音符</p>' }}
            />
          )}
          {view === 'jianpu' && (
            <div
              style={{ background: '#fff', padding: 24, borderRadius: 8, boxShadow: '0 1px 4px rgba(0,0,0,.06)', display: 'inline-block', minWidth: '100%' }}
              dangerouslySetInnerHTML={{ __html: jianpuSvg || '<p style="color:#999">没有可显示的音符</p>' }}
            />
          )}
          {view === 'tab' && (
            <TabView data={data} />
          )}
        </div>
      )}

      {/* 练琴模式 */}
      {view === 'practice' && (
        <div style={{ flex: 1, overflow: 'hidden' }}>
          <Practice data={data} />
        </div>
      )}

      {/* 主区（卷帘） */}
      {view === 'roll' && (
      <div className="editor-main">
        {/* 轨道面板 */}
        <div className="track-panel">
          {data.tracks.map((t, i) => (
            <div
              key={t.id || i}
              className={'track-row' + (i === activeTrack ? ' active' : '')}
              onClick={() => { setActiveTrack(i); setSelected(new Set()) }}
            >
              <div className="track-name truncate">{t.name}</div>
              <div className="track-meta">
                {t.notes.length} 音符 · GM{t.instrument}
              </div>
              <div className="track-btns" onClick={(e) => e.stopPropagation()}>
                <button
                  className={'mini-btn' + (t.muted ? ' on' : '')}
                  title="静音"
                  onClick={() => {
                    const tracks = data.tracks.map((x, j) =>
                      j === i ? { ...x, muted: !x.muted } : x)
                    setData({ ...data, tracks })
                  }}
                >M</button>
                <button
                  className={'mini-btn' + (t.solo ? ' solo-on' : '')}
                  title="独奏"
                  onClick={() => {
                    const tracks = data.tracks.map((x, j) =>
                      j === i ? { ...x, solo: !x.solo } : x)
                    setData({ ...data, tracks })
                  }}
                >S</button>
                <button
                  className="mini-btn"
                  title="删除轨道"
                  onClick={() => {
                    if (!confirm(`删除轨道「${t.name}」？`)) return
                    const tracks = data.tracks.filter((_, j) => j !== i)
                    setData({ ...data, tracks })
                    setActiveTrack(0)
                  }}
                >×</button>
              </div>
            </div>
          ))}
          <div style={{ padding: 10 }}>
            <button
              className="btn btn-sm"
              style={{ width: '100%' }}
              onClick={() => {
                const tracks = [...data.tracks, {
                  id: 't' + Math.random().toString(36).slice(2, 10),
                  name: `轨道${data.tracks.length + 1}`,
                  instrument: 0, channel: data.tracks.length % 16,
                  muted: false, solo: false, volume: 100, pan: 0, notes: [],
                }]
                setData({ ...data, tracks })
                setActiveTrack(tracks.length - 1)
              }}
            >+ 新增轨道</button>
          </div>
        </div>

        {/* 钢琴卷帘 */}
        <div className="piano-roll-wrap" ref={wrapRef}>
          <div style={{ display: 'flex', height: '100%' }}>
            <div style={{ width: KEY_H, flexShrink: 0, position: 'sticky', left: 0, zIndex: 5 }}>
              <canvas ref={keyRef} style={{ display: 'block' }} />
            </div>
            <div style={{ flex: 1, position: 'relative', minWidth: 0 }}>
              <div style={{ position: 'sticky', top: 0, zIndex: 6, height: 26 }}>
                <canvas ref={rulerRef} style={{ display: 'block' }} />
              </div>
              <canvas
                ref={rollRef}
                className="roll-canvas"
                tabIndex={0}
                onMouseDown={onRollDown}
                onMouseMove={onRollMove}
                onMouseUp={onRollUp}
                onMouseLeave={() => { onRollUp(); setHoverNote(null) }}
                onDoubleClick={onRollDouble}
                onContextMenu={onRollContext}
                onWheel={onWheel}
                style={{ outline: 'none' }}
              />
            </div>
          </div>
        </div>
      </div>
      )}

      {/* 乐器面板 */}
      {view === 'roll' && showInstruments && (
        <InstrumentPanel data={data} activeTrackIndex={activeTrack} />
      )}

      {/* 状态栏 */}
      <div className="statusbar">
        <span>{tr ? tr.name : '—'}</span>
        <span>{activeNotes.length} 音符</span>
        <span>选中 {selected.size}</span>
        <span>BPM {Math.round(data.bpm)}</span>
        <span>{data.timeSignature}</span>
        <span>{tool === 'select' ? '选择' : tool === 'draw' ? '画笔' : '橡皮'}</span>
        <span className="right">
          {playhead != null ? `播放中 ${playhead.toFixed(2)} 拍` : '空格播放 · Ctrl+Z 撤销 · Ctrl+S 保存'}
        </span>
      </div>
    </div>
  )
}
