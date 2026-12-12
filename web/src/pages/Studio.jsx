import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api.js'

const STYLES = [
  { id: 'pop', label: '流行', desc: '常见 1-5-6-4 进行，100 BPM' },
  { id: 'ballad', label: '抒情', desc: '慢速，72 BPM，长音' },
  { id: 'rock', label: '摇滚', desc: '有力，128 BPM，密集鼓点' },
  { id: 'jazz', label: '爵士', desc: '七和弦，96 BPM' },
  { id: 'folk', label: '民谣', desc: '朴实，92 BPM' },
]

const TONICS = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

export default function Studio() {
  const [style, setStyle] = useState('pop')
  const [bars, setBars] = useState(16)
  const [tonic, setTonic] = useState('C')
  const [density, setDensity] = useState(1)
  const [withBass, setWithBass] = useState(true)
  const [withDrums, setWithDrums] = useState(true)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [result, setResult] = useState(null)
  const nav = useNavigate()

  async function generate() {
    setBusy(true)
    setErr('')
    setResult(null)
    try {
      const r = await api.aiGenerate({
        style, bars, tonic, density, withBass, withDrums,
      })
      setResult(r)
    } catch (e) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <p className="eyebrow">AI Composer</p>
          <h1 className="h1">AI 作曲</h1>
          <p className="sub">一句话参数生成完整多轨作品 · 本地算法 · 完全免费</p>
        </div>
      </div>

      {err && <div className="alert alert-err">{err}</div>}

      <div className="grid grid-2">
        <div className="card">
          <h3 style={{ marginTop: 0, fontSize: 15 }}>风格</h3>
          <div className="grid grid-2" style={{ gap: 8 }}>
            {STYLES.map((s) => (
              <button
                key={s.id}
                className="card"
                onClick={() => setStyle(s.id)}
                style={{
                  padding: 12,
                  textAlign: 'left',
                  cursor: 'pointer',
                  borderColor: style === s.id ? 'var(--brand)' : 'var(--line)',
                  background: style === s.id ? 'var(--brand-soft)' : 'var(--bg-elev)',
                }}
              >
                <div style={{ fontWeight: 580, fontSize: 13.5 }}>{s.label}</div>
                <div className="small muted" style={{ marginTop: 2 }}>{s.desc}</div>
              </button>
            ))}
          </div>

          <div className="field mt">
            <label className="label">小节数：{bars}</label>
            <input
              type="range"
              min="4"
              max="64"
              step="4"
              value={bars}
              onChange={(e) => setBars(Number(e.target.value))}
              style={{ width: '100%' }}
            />
          </div>

          <div className="field">
            <label className="label">主音调</label>
            <select className="select" value={tonic} onChange={(e) => setTonic(e.target.value)}>
              {TONICS.map((t) => (
                <option key={t} value={t}>{t} 大调</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label className="label">
              音符密度：{density < 0.8 ? '稀疏' : density > 1.3 ? '密集' : '适中'}
            </label>
            <input
              type="range"
              min="0.5"
              max="2"
              step="0.1"
              value={density}
              onChange={(e) => setDensity(Number(e.target.value))}
              style={{ width: '100%' }}
            />
          </div>

          <div className="row" style={{ gap: 16 }}>
            <label className="row" style={{ gap: 6, cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={withBass}
                onChange={(e) => setWithBass(e.target.checked)}
              />
              贝斯轨
            </label>
            <label className="row" style={{ gap: 6, cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={withDrums}
                onChange={(e) => setWithDrums(e.target.checked)}
              />
              鼓组轨
            </label>
          </div>

          <button
            className="btn btn-primary btn-lg"
            style={{ width: '100%', marginTop: 16 }}
            onClick={generate}
            disabled={busy}
          >
            {busy ? '生成中…' : '生成作品'}
          </button>
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0, fontSize: 15 }}>生成结果</h3>
          {!result ? (
            <div className="empty" style={{ padding: '42px 12px' }}>
              <div className="empty-icon">✨</div>
              <div className="empty-title">还没有生成</div>
              <p className="small">点左边的「生成作品」试试</p>
            </div>
          ) : (
            <>
              <div className="alert alert-ok">
                生成完成！{result.stats.tracks} 轨 / {result.stats.notes} 音符 /
                {result.stats.bars} 小节
              </div>
              <table className="table">
                <tbody>
                  <tr><td className="muted">轨道</td><td className="mono">{result.stats.tracks}</td></tr>
                  <tr><td className="muted">音符</td><td className="mono">{result.stats.notes}</td></tr>
                  <tr><td className="muted">BPM</td><td className="mono">{Math.round(result.stats.bpm)}</td></tr>
                  <tr><td className="muted">时长</td><td className="mono">{result.stats.durationSec} 秒</td></tr>
                  <tr><td className="muted">随机种子</td><td className="mono">{result.seed}</td></tr>
                </tbody>
              </table>
              <div className="row mt">
                <button
                  className="btn btn-primary"
                  onClick={() => nav(`/editor/${result.projectId}`)}
                >
                  打开编辑器
                </button>
                <button className="btn" onClick={generate}>重新生成</button>
              </div>
            </>
          )}
        </div>
      </div>

      <div className="card mt">
        <h3 style={{ marginTop: 0, fontSize: 14.5 }}>底层算法说明（不含糊）</h3>
        <ul className="small muted" style={{ margin: 0, paddingLeft: 20, lineHeight: 1.9 }}>
          <li><strong>和弦</strong>：内置流行音乐常用进行库（1-5-6-4、6-4-1-5 等），按风格随机选取</li>
          <li><strong>旋律</strong>：受和弦约束的加权随机游走 —— 优先和弦音、倾向级进、避免大跳</li>
          <li><strong>贝斯</strong>：跟随和弦根音，半拍节奏</li>
          <li><strong>鼓</strong>：底鼓 / 军鼓 / 踩镲的标准流行节奏型</li>
          <li>同一个随机种子能复现同一首，方便调参</li>
          <li>这是<strong>确定性算法</strong>，不是神经网络 —— 优点是秒出、免费、可解释；缺点是不如大模型有创造性。想要神经网络版本见文档「扩展」章节（可接 magenta ONNX 模型）</li>
        </ul>
      </div>
    </div>
  )
}
