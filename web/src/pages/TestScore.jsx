import { useState, useEffect } from 'react'
import { api } from '../api.js'
import { renderScore } from '../editor/scoreRender.js'

export default function TestScore() {
  const [state, setState] = useState('loading')
  const [svgs, setSvgs] = useState([])
  const [err, setErr] = useState('')
  const [xml, setXml] = useState('')
  const [title, setTitle] = useState('')

  useEffect(() => {
    ;(async () => {
      try {
        // 优先用 URL 参数指定的工程，否则用小星星（4 小节，便于核对）
        const qs = new URLSearchParams(location.search)
        const wanted = qs.get('id')
        const r = await api.listProjects()
        let data = null
        let pickedName = ''
        const target = wanted
          ? r.projects.find((p) => p.id === wanted)
          : r.projects.find((p) => p.name.includes('小星星'))
        if (target) {
          const full = await api.getProject(target.id)
          data = full.data
          pickedName = full.name
        }
        if (!data) {
          data = {
            bpm: 100, timeSignature: '4/4',
            tracks: [{
              name: '测试', instrument: 0,
              notes: [
                { pitch: 60, start: 0, dur: 1, vel: 96 },
                { pitch: 62, start: 1, dur: 1, vel: 96 },
                { pitch: 64, start: 2, dur: 1, vel: 96 },
                { pitch: 65, start: 3, dur: 1, vel: 96 },
                { pitch: 67, start: 4, dur: 1, vel: 96 },
                { pitch: 69, start: 5, dur: 1, vel: 96 },
                { pitch: 71, start: 6, dur: 2, vel: 96 },
              ],
            }],
          }
          pickedName = '内置测试旋律'
        }
        setTitle(pickedName)
        const result = await renderScore(data, { scale: 38, pageWidth: 1400 })
        setSvgs(result.svgs)
        setXml(result.xml)
        setState('done')
      } catch (e) {
        setErr(e.message + '\n' + (e.stack || ''))
        setState('error')
      }
    })()
  }, [])

  return (
    <div className="page">
      <h1 className="h1">Verovio 渲染测试</h1>
      <p className="sub">验证 MusicXML → SVG 五线谱排版是否可用</p>

      {state === 'loading' && <div className="alert alert-info">正在加载 verovio WASM（约 7MB，首次较慢）…</div>}
      {state === 'error' && <div className="alert alert-err" style={{ whiteSpace: 'pre-wrap' }}>{err}</div>}

      {state === 'done' && (
        <>
          <div className="alert alert-ok">
            「{title}」渲染成功！共 {svgs.length} 页
          </div>
          {svgs.map((svg, i) => (
            <div
              key={i}
              className="card"
              style={{ marginBottom: 14, overflow: 'auto' }}
              dangerouslySetInnerHTML={{ __html: svg }}
            />
          ))}
          <details className="card">
            <summary style={{ cursor: 'pointer', fontWeight: 550 }}>查看生成的 MusicXML</summary>
            <pre style={{ fontSize: 11, overflow: 'auto', maxHeight: 400 }}>{xml}</pre>
          </details>
        </>
      )}
    </div>
  )
}
