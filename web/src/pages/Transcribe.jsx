import { useState, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api.js'

export default function Transcribe() {
  const [file, setFile] = useState(null)
  const [name, setName] = useState('')
  const [bpm, setBpm] = useState('')
  const [busy, setBusy] = useState(false)
  const [step, setStep] = useState('')
  const [err, setErr] = useState('')
  const [result, setResult] = useState(null)
  const [over, setOver] = useState(false)
  const fileRef = useRef(null)
  const nav = useNavigate()

  function pick(f) {
    if (!f) return
    const ext = f.name.split('.').pop().toLowerCase()
    if (!['mp3', 'wav', 'flac', 'm4a', 'ogg'].includes(ext)) {
      setErr('只支持 MP3 / WAV / FLAC / M4A / OGG')
      return
    }
    if (f.size > 200 * 1024 * 1024) {
      setErr('文件超过 200MB')
      return
    }
    setErr('')
    setFile(f)
  }

  async function run() {
    if (!file) return
    setBusy(true)
    setErr('')
    setResult(null)
    setStep('正在分析音频…')
    try {
      const t = setTimeout(() => setStep('正在提取音高与节奏…'), 900)
      const r = await api.transcribeAudio(file, name || file.name.replace(/\.[^.]+$/, ''), bpm || undefined)
      clearTimeout(t)
      setResult(r)
      setStep('')
    } catch (e) {
      setErr(e.message)
      setStep('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <p className="eyebrow">Audio → MIDI</p>
          <h1 className="h1">音频转录</h1>
          <p className="sub">
            上传录音，本地提取音高和节奏生成多轨工程 · 离线运行 · 不花钱
          </p>
        </div>
      </div>

      {err && <div className="alert alert-err">{err}</div>}

      {!result ? (
        <>
          <div
            className={'drop' + (over ? ' over' : '')}
            onClick={() => fileRef.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setOver(true) }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => {
              e.preventDefault()
              setOver(false)
              pick(e.dataTransfer.files?.[0])
            }}
          >
            <div className="drop-icon">🎧</div>
            <div className="drop-title">
              {file ? file.name : '点击选择音频 或 拖进来'}
            </div>
            <div className="drop-hint">
              支持 MP3 / WAV / FLAC / M4A / OGG · 单文件 ≤ 200MB
            </div>
            <input
              ref={fileRef}
              type="file"
              hidden
              accept=".mp3,.wav,.flac,.m4a,.ogg,audio/*"
              onChange={(e) => {
                pick(e.target.files?.[0])
                e.target.value = ''
              }}
            />
          </div>

          {file && (
            <div className="card mt">
              <div className="field">
                <label className="label">工程名称</label>
                <input
                  className="input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder={file.name.replace(/\.[^.]+$/, '')}
                />
              </div>
              <div className="field">
                <label className="label">BPM（可选，留空自动检测）</label>
                <input
                  className="input"
                  type="number"
                  value={bpm}
                  onChange={(e) => setBpm(e.target.value)}
                  placeholder="例如 120"
                />
              </div>

              <button
                className="btn btn-primary btn-lg"
                style={{ width: '100%' }}
                onClick={run}
                disabled={busy}
              >
                {busy ? step || '处理中…' : '开始转录'}
              </button>

              {busy && (
                <div className="mt">
                  <div className="progress">
                    <div className="progress-bar" style={{ width: '60%' }} />
                  </div>
                  <p className="small muted center" style={{ marginTop: 8 }}>{step}</p>
                </div>
              )}
            </div>
          )}
        </>
      ) : (
        <div className="card">
          <div className="alert alert-ok">
            转录完成！提取到 {result.notes} 个音符，时长 {result.durationSec} 秒
          </div>
          <table className="table mt">
            <tbody>
              <tr><td className="muted">引擎</td><td className="mono">{result.engine}</td></tr>
              <tr><td className="muted">音符数</td><td className="mono">{result.notes}</td></tr>
              <tr><td className="muted">检测到的 BPM</td><td className="mono">{result.bpm.toFixed(1)}</td></tr>
              <tr><td className="muted">音频时长</td><td className="mono">{result.durationSec} 秒</td></tr>
              <tr><td className="muted">采样率</td><td className="mono">{result.audio?.sampleRate} Hz</td></tr>
            </tbody>
          </table>
          <div className="row mt">
            <button
              className="btn btn-primary btn-lg"
              onClick={() => nav(`/editor/${result.projectId}`)}
            >
              打开编辑器
            </button>
            <button
              className="btn"
              onClick={() => { setResult(null); setFile(null); setName(''); setBpm('') }}
            >
              再来一首
            </button>
          </div>
        </div>
      )}

      <div className="card mt">
        <h3 style={{ marginTop: 0, fontSize: 14.5 }}>转录效果说明</h3>
        <ul className="small muted" style={{ margin: 0, paddingLeft: 20, lineHeight: 1.9 }}>
          <li>引擎：<code>librosa</code> pYIN 基频检测，纯算法、无模型、完全本地</li>
          <li><strong>单声部旋律</strong>（人声、笛子、独奏）效果最好</li>
          <li>和弦密集的流行歌只能抓到主旋律，无法完整分轨</li>
          <li>想要更专业的多轨分离（人声/鼓/贝斯/其他），需要装 <code>demucs</code>（约 300MB 模型，CPU 也能跑，但慢）—— 见文档「扩展」章节</li>
          <li>转录结果是真实音符，可以在编辑器里改</li>
        </ul>
      </div>
    </div>
  )
}
