import { useState, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api.js'

export default function Recognize() {
  const [files, setFiles] = useState([])
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [step, setStep] = useState('')
  const [err, setErr] = useState('')
  const [result, setResult] = useState(null)
  const [over, setOver] = useState(false)
  const fileRef = useRef(null)
  const nav = useNavigate()

  function addFiles(list) {
    const ok = []
    for (const f of list) {
      const ext = f.name.split('.').pop().toLowerCase()
      if (['png', 'jpg', 'jpeg', 'bmp', 'tif', 'tiff', 'webp', 'pdf'].includes(ext)) {
        if (f.size > 60 * 1024 * 1024) {
          setErr(`${f.name} 超过 60MB`)
          continue
        }
        ok.push(f)
      } else {
        setErr(`${f.name} 不是支持的格式（PNG/JPG/PDF）`)
      }
    }
    setFiles((p) => [...p, ...ok])
  }

  async function run() {
    if (files.length === 0) return
    setBusy(true)
    setErr('')
    setResult(null)
    setStep('正在上传乐谱…')
    try {
      const timer = setTimeout(() => setStep('正在识别音符（首次可能要十几秒）…'), 800)
      const r = await api.omrRecognize(files, name || '识谱工程')
      clearTimeout(timer)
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
          <p className="eyebrow">OMR · Optical Music Recognition</p>
          <h1 className="h1">乐谱识别</h1>
          <p className="sub">
            上传五线谱图片或 PDF，本地识别成可编辑的多轨工程 · 完全离线 · 不花钱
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
              addFiles(e.dataTransfer.files)
            }}
          >
            <div className="drop-icon">🎼</div>
            <div className="drop-title">点击选择 或 拖进来</div>
            <div className="drop-hint">
              支持 PNG / JPG / BMP / TIFF / PDF · 多页可一次选 · 单文件 ≤ 60MB
            </div>
            <input
              ref={fileRef}
              type="file"
              multiple
              hidden
              accept=".png,.jpg,.jpeg,.bmp,.tif,.tiff,.webp,.pdf"
              onChange={(e) => {
                addFiles(e.target.files)
                e.target.value = ''
              }}
            />
          </div>

          {files.length > 0 && (
            <div className="card mt">
              <div className="row mb">
                <strong>已选 {files.length} 个文件</strong>
                <button className="btn btn-sm right" onClick={() => setFiles([])}>
                  清空
                </button>
              </div>
              {files.map((f, i) => (
                <div
                  key={i}
                  className="row"
                  style={{
                    padding: '7px 0',
                    borderBottom: i < files.length - 1 ? '1px solid var(--line)' : 'none',
                  }}
                >
                  <span className="truncate" style={{ flex: 1 }}>{f.name}</span>
                  <span className="small muted mono">
                    {(f.size / 1024 / 1024).toFixed(2)} MB
                  </span>
                  <button
                    className="btn btn-sm btn-ghost"
                    onClick={() => setFiles(files.filter((_, j) => j !== i))}
                  >
                    移除
                  </button>
                </div>
              ))}

              <div className="field mt">
                <label className="label">工程名称</label>
                <input
                  className="input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="留空则自动命名"
                />
              </div>

              <button
                className="btn btn-primary btn-lg"
                style={{ width: '100%' }}
                onClick={run}
                disabled={busy}
              >
                {busy ? step || '处理中…' : '开始识别'}
              </button>

              {busy && (
                <div className="mt">
                  <div className="progress">
                    <div className="progress-bar" style={{ width: '65%' }} />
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
            识别完成！共 {result.pages} 页，得到 {result.stats.tracks} 条轨道、
            {result.stats.notes} 个音符
          </div>

          <table className="table mt">
            <tbody>
              <tr><td className="muted">识别引擎</td><td className="mono">{result.engine}</td></tr>
              <tr><td className="muted">页数</td><td className="mono">{result.pages}</td></tr>
              <tr><td className="muted">轨道</td><td className="mono">{result.stats.tracks}</td></tr>
              <tr><td className="muted">音符</td><td className="mono">{result.stats.notes}</td></tr>
              <tr><td className="muted">BPM</td><td className="mono">{Math.round(result.stats.bpm)}</td></tr>
              <tr><td className="muted">小节</td><td className="mono">{result.stats.bars}</td></tr>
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
              onClick={() => { setResult(null); setFiles([]); setName('') }}
            >
              继续识别下一份
            </button>
          </div>
        </div>
      )}

      <div className="card mt">
        <h3 style={{ marginTop: 0, fontSize: 14.5 }}>识别效果说明</h3>
        <ul className="small muted" style={{ margin: 0, paddingLeft: 20, lineHeight: 1.9 }}>
          <li>用的是开源引擎 <code>homr</code>（ONNX 模型），完全在本地跑，不上传任何东西</li>
          <li>印刷体五线谱效果最好；手写谱、低分辨率扫描件准确率会下降</li>
          <li>识别出的音符进入真正的工程，可以在编辑器里任意改</li>
        </ul>
      </div>
    </div>
  )
}
