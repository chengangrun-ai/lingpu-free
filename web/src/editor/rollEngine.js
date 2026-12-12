// 钢琴卷帘绘制与交互引擎（Canvas 2D，无外部依赖）
export const NOTE_H = 14          // 每个半音行高
export const BEAT_W = 48          // 每拍宽
export const LOWEST = 21          // A0
export const HIGHEST = 108        // C8
export const ROWS = HIGHEST - LOWEST + 1

const COL = {
  bg: '#f7f6f2',
  rowWhite: '#ffffff',
  rowBlack: '#f0efe9',
  gridBeat: 'rgba(22,24,31,0.09)',
  gridBar: 'rgba(22,24,31,0.22)',
  gridSub: 'rgba(22,24,31,0.04)',
  keyWhite: '#ffffff',
  keyBlack: '#ecebe5',
  keyText: '#8b909e',
  note: '#5868af',
  noteSel: '#7b8bd4',
  noteStroke: '#3d4a80',
  noteVel: 'rgba(255,255,255,0.35)',
  playhead: '#d94f3d',
  selectBox: 'rgba(88,104,175,0.18)',
  selectBoxLine: '#5868af',
}

export function isBlackKey(pitch) {
  return [1, 3, 6, 8, 10].includes(pitch % 12)
}

export function noteName(pitch) {
  const n = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
  return n[pitch % 12] + (Math.floor(pitch / 12) - 1)
}

export function pitchToY(pitch) {
  return (HIGHEST - pitch) * NOTE_H
}

export function yToPitch(y) {
  return HIGHEST - Math.floor(y / NOTE_H)
}

export function beatToX(beat, scrollX = 0) {
  return beat * BEAT_W - scrollX
}

export function xToBeat(x, scrollX = 0) {
  return (x + scrollX) / BEAT_W
}

// ---------- 主绘制 ----------
export function drawRoll(ctx, opts) {
  const {
    width, height, scrollX, scrollY,
    tracks, activeTrack, beatWidth = BEAT_W, noteHeight = NOTE_H,
    selected = new Set(), typeSize = 1,
    showGrid = true, timeSigBeats = 4, bpm = 120,
    tool = 'select', selectRect = null, hoverNote = null,
    loopStart = null, loopEnd = null, playheadBeat = null,
  } = opts

  const bw = beatWidth
  const nh = noteHeight

  ctx.clearRect(0, 0, width, height)
  ctx.fillStyle = COL.bg
  ctx.fillRect(0, 0, width, height)

  const firstRow = Math.floor(scrollY / nh)
  const lastRow = Math.min(ROWS - 1, firstRow + Math.ceil(height / nh) + 1)
  const firstBeat = Math.floor(scrollX / bw) - 1
  const lastBeat = firstBeat + Math.ceil(width / bw) + 2

  // 行背景（黑白键交替）
  for (let r = firstRow; r <= lastRow; r++) {
    const pitch = HIGHEST - r
    const y = r * nh - scrollY
    ctx.fillStyle = isBlackKey(pitch) ? COL.rowBlack : COL.rowWhite
    ctx.fillRect(0, y, width, nh)
    if (pitch % 12 === 0) {
      ctx.fillStyle = 'rgba(22,24,31,0.07)'
      ctx.fillRect(0, y + nh - 1, width, 1)
    }
  }

  // 网格
  if (showGrid) {
    const sub = tool === 'draw' ? 4 : 1
    for (let b = firstBeat; b <= lastBeat; b++) {
      const x = b * bw - scrollX
      if (x < -2 || x > width + 2) continue
      const isBar = b % timeSigBeats === 0
      ctx.fillStyle = isBar ? COL.gridBar : COL.gridBeat
      ctx.fillRect(x, 0, isBar ? 1.6 : 1, height)

      if (tool === 'draw' && sub > 1) {
        for (let s = 1; s < sub; s++) {
          const sx = x + (bw / sub) * s
          if (sx < 0 || sx > width) continue
          ctx.fillStyle = COL.gridSub
          ctx.fillRect(sx, 0, 1, height)
        }
      }
    }
  }

  // 循环区间
  if (loopStart != null && loopEnd != null && loopEnd > loopStart) {
    const x1 = loopStart * bw - scrollX
    const x2 = loopEnd * bw - scrollX
    ctx.fillStyle = 'rgba(201,130,9,0.08)'
    ctx.fillRect(x1, 0, x2 - x1, height)
    ctx.fillStyle = 'rgba(201,130,9,0.5)'
    ctx.fillRect(x1, 0, 2, height)
    ctx.fillRect(x2 - 2, 0, 2, height)
  }

  // 非当前轨道的音符（淡显）
  for (let ti = 0; ti < tracks.length; ti++) {
    if (ti === activeTrack) continue
    const tr = tracks[ti]
    if (tr.muted) continue
    for (const n of tr.notes) {
      const x = n.start * bw - scrollX
      const w = Math.max(3, n.dur * bw)
      if (x + w < 0 || x > width) continue
      const y = pitchToY(n.pitch) - scrollY
      if (y + nh < 0 || y > height) continue
      ctx.fillStyle = 'rgba(139,144,158,0.28)'
      ctx.fillRect(x, y + 1.5, w, nh - 3)
    }
  }

  // 当前轨道音符
  const tr = tracks[activeTrack]
  if (tr) {
    for (const n of tr.notes) {
      const x = n.start * bw - scrollX
      const w = Math.max(3, n.dur * bw)
      if (x + w < -4 || x > width + 4) continue
      const y = pitchToY(n.pitch) - scrollY
      if (y + nh < -4 || y > height + 4) continue

      const key = `${activeTrack}:${n.start}:${n.pitch}`
      const sel = selected.has(key)
      const isHover = hoverNote === n

      ctx.fillStyle = sel ? COL.noteSel : COL.note
      if (isHover && !sel) ctx.fillStyle = '#6474bd'

      const rad = Math.min(3.5, w / 2)
      roundRect(ctx, x, y + 1.5, w, nh - 3, rad)
      ctx.fill()

      ctx.strokeStyle = COL.noteStroke
      ctx.lineWidth = 1
      ctx.stroke()

      // 力度条
      const vh = Math.max(2, (nh - 4) * (n.vel / 127))
      ctx.fillStyle = COL.noteVel
      ctx.fillRect(x + 1, y + 1.5 + (nh - 3 - vh) / 2, 2, vh)

      // 音名（够宽才画）
      if (w > 30 && nh >= 12) {
        ctx.fillStyle = 'rgba(255,255,255,0.88)'
        ctx.font = `${Math.min(10, nh - 4)}px -apple-system, sans-serif`
        ctx.textBaseline = 'middle'
        ctx.fillText(noteName(n.pitch), x + 5, y + nh / 2)
      }
    }
  }

  // 选择框
  if (selectRect) {
    ctx.fillStyle = COL.selectBox
    ctx.strokeStyle = COL.selectBoxLine
    ctx.lineWidth = 1
    ctx.setLineDash([4, 3])
    ctx.fillRect(selectRect.x, selectRect.y, selectRect.w, selectRect.h)
    ctx.strokeRect(selectRect.x, selectRect.y, selectRect.w, selectRect.h)
    ctx.setLineDash([])
  }

  // 播放头
  if (playheadBeat != null) {
    const px = playheadBeat * bw - scrollX
    if (px >= -1 && px <= width + 1) {
      ctx.fillStyle = COL.playhead
      ctx.fillRect(px, 0, 2, height)
      ctx.beginPath()
      ctx.moveTo(px - 5, 0)
      ctx.lineTo(px + 7, 0)
      ctx.lineTo(px + 1, 8)
      ctx.closePath()
      ctx.fill()
    }
  }
}

// ---------- 左侧钢琴键 ----------
export function drawKeyboard(ctx, opts) {
  const { width, height, scrollY, noteHeight = NOTE_H, hoverPitch = null } = opts
  const nh = noteHeight
  ctx.clearRect(0, 0, width, height)
  ctx.fillStyle = '#faf9f5'
  ctx.fillRect(0, 0, width, height)

  const firstRow = Math.floor(scrollY / nh)
  const lastRow = Math.min(ROWS - 1, firstRow + Math.ceil(height / nh) + 1)

  for (let r = firstRow; r <= lastRow; r++) {
    const pitch = HIGHEST - r
    const y = r * nh - scrollY
    const black = isBlackKey(pitch)
    ctx.fillStyle = black ? COL.keyBlack : COL.keyWhite
    ctx.fillRect(0, y, width, nh)
    ctx.strokeStyle = 'rgba(22,24,31,0.12)'
    ctx.lineWidth = 1
    ctx.strokeRect(0.5, y + 0.5, width - 1, nh - 1)

    if (pitch === hoverPitch) {
      ctx.fillStyle = 'rgba(88,104,175,0.18)'
      ctx.fillRect(0, y, width, nh)
    }

    // C 音标注
    if (pitch % 12 === 0 && nh >= 11) {
      ctx.fillStyle = COL.keyText
      ctx.font = `${Math.min(10, nh - 3)}px -apple-system, sans-serif`
      ctx.textBaseline = 'middle'
      ctx.fillText(noteName(pitch), 6, y + nh / 2)
    }
  }

  // 右侧分隔线
  ctx.fillStyle = 'rgba(22,24,31,0.16)'
  ctx.fillRect(width - 1, 0, 1, height)
}

// ---------- 顶部标尺 ----------
export function drawRuler(ctx, opts) {
  const { width, height, scrollX, beatWidth = BEAT_W, timeSigBeats = 4 } = opts
  const bw = beatWidth
  ctx.clearRect(0, 0, width, height)
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, width, height)

  const firstBeat = Math.floor(scrollX / bw) - 1
  const lastBeat = firstBeat + Math.ceil(width / bw) + 2

  ctx.textBaseline = 'middle'
  ctx.font = '10px -apple-system, sans-serif'

  for (let b = firstBeat; b <= lastBeat; b++) {
    const x = b * bw - scrollX
    if (x < -30 || x > width + 30) continue
    const isBar = b % timeSigBeats === 0
    ctx.fillStyle = isBar ? 'rgba(22,24,31,0.35)' : 'rgba(22,24,31,0.14)'
    ctx.fillRect(x, height - (isBar ? 12 : 6), 1, isBar ? 12 : 6)
    if (isBar) {
      ctx.fillStyle = '#5a5f6e'
      ctx.fillText(String(b / timeSigBeats + 1), x + 4, height / 2 - 1)
    }
  }
  ctx.fillStyle = 'rgba(22,24,31,0.14)'
  ctx.fillRect(0, height - 1, width, 1)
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

// ---------- 命中测试 ----------
export function hitTest(notes, x, y, opts) {
  const { scrollX, scrollY, beatWidth = BEAT_W, noteHeight = NOTE_H } = opts
  const bw = beatWidth
  const nh = noteHeight
  for (let i = notes.length - 1; i >= 0; i--) {
    const n = notes[i]
    const nx = n.start * bw - scrollX
    const nw = Math.max(3, n.dur * bw)
    const ny = pitchToY(n.pitch) - scrollY
    if (x >= nx && x <= nx + nw && y >= ny && y <= ny + nh) return { note: n, index: i }
  }
  return null
}

// ---------- 简单合成器（Web Audio） ----------
export class Synth {
  constructor() {
    this.ctx = null
    this.master = null
  }

  ensure() {
    if (this.ctx) return this.ctx
    const AC = window.AudioContext || window.webkitAudioContext
    this.ctx = new AC()
    this.master = this.ctx.createGain()
    this.master.gain.value = 0.22
    this.master.connect(this.ctx.destination)
    return this.ctx
  }

  resume() {
    this.ensure()
    if (this.ctx.state === 'suspended') this.ctx.resume()
  }

  midiToFreq(m) {
    return 440 * Math.pow(2, (m - 69) / 12)
  }

  playNote(pitch, when, dur, velocity = 96, waveform = 'triangle') {
    const ctx = this.ensure()
    const t0 = when ?? ctx.currentTime
    const d = Math.max(0.04, dur)
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.type = waveform
    osc.frequency.value = this.midiToFreq(pitch)
    const peak = Math.max(0.03, (velocity / 127) * 0.5)
    gain.gain.setValueAtTime(0, t0)
    gain.gain.linearRampToValueAtTime(peak, t0 + 0.012)
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + d)
    osc.connect(gain)
    gain.connect(this.master)
    osc.start(t0)
    osc.stop(t0 + d + 0.05)
  }

  playDrum(pitch, when) {
    // 通道 9 的简单鼓声
    const ctx = this.ensure()
    const t0 = when ?? ctx.currentTime
    if (pitch === 36 || pitch === 35) {
      // 底鼓
      const osc = ctx.createOscillator()
      const g = ctx.createGain()
      osc.frequency.setValueAtTime(140, t0)
      osc.frequency.exponentialRampToValueAtTime(45, t0 + 0.12)
      g.gain.setValueAtTime(0.7, t0)
      g.gain.exponentialRampToValueAtTime(0.001, t0 + 0.16)
      osc.connect(g)
      g.connect(this.master)
      osc.start(t0)
      osc.stop(t0 + 0.2)
    } else if (pitch === 38 || pitch === 40) {
      // 军鼓：白噪声
      const bufSize = Math.floor(ctx.sampleRate * 0.14)
      const buf = ctx.createBuffer(1, bufSize, ctx.sampleRate)
      const d = buf.getChannelData(0)
      for (let i = 0; i < bufSize; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / bufSize)
      const src = ctx.createBufferSource()
      src.buffer = buf
      const g = ctx.createGain()
      g.gain.value = 0.35
      const bp = ctx.createBiquadFilter()
      bp.type = 'bandpass'
      bp.frequency.value = 1800
      src.connect(bp)
      bp.connect(g)
      g.connect(this.master)
      src.start(t0)
    } else {
      // 踩镲：短噪声
      const bufSize = Math.floor(ctx.sampleRate * 0.05)
      const buf = ctx.createBuffer(1, bufSize, ctx.sampleRate)
      const d = buf.getChannelData(0)
      for (let i = 0; i < bufSize; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / bufSize)
      const src = ctx.createBufferSource()
      src.buffer = buf
      const g = ctx.createGain()
      g.gain.value = 0.12
      const hp = ctx.createBiquadFilter()
      hp.type = 'highpass'
      hp.frequency.value = 6000
      src.connect(hp)
      hp.connect(g)
      g.connect(this.master)
      src.start(t0)
    }
  }

  stopAll() {
    if (this.ctx && this.master) {
      this.master.gain.cancelScheduledValues(this.ctx.currentTime)
      this.master.gain.setValueAtTime(0, this.ctx.currentTime)
      setTimeout(() => {
        if (this.master) this.master.gain.value = 0.22
      }, 80)
    }
  }
}

export const synth = new Synth()
