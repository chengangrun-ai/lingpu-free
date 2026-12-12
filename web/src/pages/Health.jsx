import { useEffect, useState } from 'react'
import { api } from '../api.js'

export default function Health() {
  const [h, setH] = useState(null)
  const [err, setErr] = useState('')

  useEffect(() => {
    api.health().then(setH).catch((e) => setErr(e.message))
  }, [])

  const label = {
    omr: '乐谱识别 OMR',
    audio: '音频转录',
    midi: 'MIDI 引擎',
    musicxml: 'MusicXML 解析',
    ai: 'AI 作曲算法',
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <p className="eyebrow">System</p>
          <h1 className="h1">系统状态</h1>
          <p className="sub">所有能力都在这台电脑上本地运行</p>
        </div>
      </div>

      {err && <div className="alert alert-err">{err}</div>}

      {h && (
        <>
          <div className="card">
            <div className="row mb">
              <strong>{h.app}</strong>
              <span className="badge badge-brand">{h.version}</span>
              <span className="badge badge-ok right">服务正常</span>
            </div>
            <table className="table">
              <thead>
                <tr>
                  <th>能力</th>
                  <th>状态</th>
                  <th>引擎</th>
                  <th>说明</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(h.capabilities).map(([k, v]) => (
                  <tr key={k}>
                    <td style={{ fontWeight: 550 }}>{label[k] || k}</td>
                    <td>
                      {v.available
                        ? <span className="badge badge-ok">可用</span>
                        : <span className="badge badge-err">不可用</span>}
                    </td>
                    <td className="mono small">{v.engine}</td>
                    <td className="small muted">{v.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="card mt">
            <h3 style={{ marginTop: 0, fontSize: 14.5 }}>离线可用性</h3>
            <p className="small muted" style={{ margin: 0, lineHeight: 1.9 }}>
              <strong>全部核心功能都能离线使用。</strong>模型在首次安装时下载一次（约 157MB），
              之后断网也能正常识谱、转录、生成、导出。<br />
              没有任何功能依赖外部服务器、账号或付费接口。
            </p>
          </div>
        </>
      )}
    </div>
  )
}
