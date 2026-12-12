/**
 * 音频波形轨道：上传音频后显示波形，可随时间轴对齐到工程里
 * 原版 lingpu 的做法是每条音频轨道一条波形，可静音/调音量/独奏
 */
import { useCallback, useEffect, useRef, useState } from 'react'

/** 从 File 解析波形峰值 */
export async function extractPeaks(file, buckets = 1000) {
  const arrayBuf = await file.arrayBuffer()
  const AC = window.AudioContext || window.webkitAudioContext
  const ctx = new AC()
  let audioBuf
  try {
    audioBuf = await ctx.decodeAudioData(arrayBuf)
  } finally {
    ctx.close()
  }
  const data = audioBuf.getChannelData(0)
  const step = Math.max(1, Math.floor(data.length / buckets))
  const peaks = new Float32Array(buckets)
  for (let i = 0; i < buckets; i++) {
    let max = 0
    const start = i * step
    const end = Math.min(data.length, start + step)
    for (let j = start; j < end; j++) {
      const v = Math.abs(data[j])
      if (v > max) max = v
    }
    peaks[i] = max
  }
  return {
    peaks,
    duration: audioBuf.duration,
    sampleRate: audioBuf.sampleRate,
    channels: audioBuf.numberOfChannels,
  }
}

export default function AudioTrack({ file, name, onExtract, playing, playheadBeat, bpm = 120 }) {
  const canvasRef = useRef(null)
  const [peaks, setPeaks] = useState(null)
  const [err, setErr] = useState('')
  const [loading, setLoading] = useState(false)
  const [volume, setVolume] = useState(100)
  const [muted, setMuted] = useState(false)

  useEffect(() => {
    if (!file) return
    let alive = true
    setLoading(true)
    extractPeaks(file, 1200)
      .then((r) => {
        if (!alive) return
        setPeaks(r)
        onExtract?.(r)
      })
      .catch((e) => alive && setErr('波形解析失败: ' + e.message))
      .finally(() => alive && setLoading(false))
    return () => { alive = false }
  }, [file])

  const draw = useCallback(() => {
    const cv = canvasRef.current
    if (!cv || !peaks) return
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

    // 背景
    ctx.fillStyle = muted ? 'rgba(0,0,0,.04)' : 'rgba(88,104,175,.05)'
    ctx.fillRect(0, 0, w, h)

    const mid = h / 2
    const amp = (h / 2) * (volume / 100) * 0.92
    const n = peaks.peaks.length

    // 波形
    ctx.strokeStyle = muted ? 'rgba(0,0,0,.18)' : 'rgba(88,104,175,.85)'
    ctx.lineWidth = 1
    ctx.beginPath()
    for (let i = 0; i < n; i++) {
      const x = (i / n) * w
      const a = peaks.peaks[i] * amp
      if (i === 0) ctx.moveTo(x, mid - a)
      else ctx.lineTo(x, mid - a)
    }
    for (let i = n - 1; i >= 0; i--) {
      const x = (i / n) * w
      const a = peaks.peaks[i] * amp
      ctx.lineTo(x, mid + a)
    }
    ctx.closePath()
    ctx.fillStyle = muted ? 'rgba(0,0,0,.10)' : 'rgba(88,104,175,.28)'
    ctx.fill()
    ctx.stroke()

    // 中线
    ctx.strokeStyle = 'rgba(0,0,0,.12)'
    ctx.beginPath()
    ctx.moveTo(0, mid)
    ctx.lineTo(w, mid)
    ctx.stroke()
  }, [peaks, volume, muted])

  useEffect(() => {
    draw()
  }, [draw])

  useEffect(() => {
    const onResize = () => draw()
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [draw])

  return (
    <div style={{ display: 'flex', alignItems: 'stretch', borderBottom: '1px solid var(--line)' }}>
      <div style={{ width: 170, padding: '8px 10px', borderRight: '1px solid var(--line)', flexShrink: 0 }}>
        <div style={{ fontSize: 12.5, fontWeight: 550, marginBottom: 3 }} className="truncate">
          {name || file?.name || '音频轨道'}
        </div>
        <div style={{ fontSize: 10.5, color: 'var(--fg-mute)', marginBottom: 5 }}>
          {peaks ? `${peaks.duration.toFixed(1)}s · ${peaks.sampleRate}Hz` : loading ? '解析中…' : '—'}
        </div>
        <div className="row" style={{ gap: 3 }}>
          <button
            className={'mini-btn' + (muted ? ' on' : '')}
            onClick={() => setMuted((m) => !m)}
            title="静音"
          >M</button>
          <input
            type="range"
            min="0"
            max="100"
            value={volume}
            onChange={(e) => setVolume(Number(e.target.value))}
            style={{ flex: 1, height: 16 }}
            title={`音量 ${volume}%`}
          />
        </div>
      </div>
      <div style={{ flex: 1, height: 64, position: 'relative', minWidth: 0 }}>
        <canvas ref={canvasRef} style={{ display: 'block' }} />
        {err && (
          <div style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', fontSize: 11, color: 'var(--err)' }}>
            {err}
          </div>
        )}
      </div>
    </div>
  )
}
