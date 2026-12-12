import { useEffect, useState, useRef } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { api, fmtTime } from '../api.js'
import { useAuth } from '../store/auth.jsx'

export default function Dashboard() {
  const [projects, setProjects] = useState([])
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState('')
  const nav = useNavigate()
  const { logout } = useAuth()
  const midiRef = useRef(null)
  const xmlRef = useRef(null)

  async function load() {
    setLoading(true)
    try {
      const r = await api.listProjects()
      setProjects(r.projects)
    } catch (e) {
      setErr(e.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [])

  async function newProject() {
    setBusy('new')
    try {
      const r = await api.createProject({ name: '未命名工程' })
      nav(`/editor/${r.id}`)
    } catch (e) {
      setErr(e.message)
    } finally {
      setBusy('')
    }
  }

  async function del(p) {
    if (!confirm(`确定删除「${p.name}」？这个操作不能撤销。`)) return
    setBusy(p.id)
    try {
      await api.deleteProject(p.id)
      await load()
    } catch (e) {
      setErr(e.message)
    } finally {
      setBusy('')
    }
  }

  async function dup(p) {
    setBusy(p.id)
    try {
      const r = await api.duplicateProject(p.id)
      nav(`/editor/${r.id}`)
    } catch (e) {
      setErr(e.message)
    } finally {
      setBusy('')
    }
  }

  async function onMidi(e) {
    const f = e.target.files?.[0]
    if (!f) return
    setBusy('midi')
    setErr('')
    try {
      const r = await api.importMidi(f)
      nav(`/editor/${r.projectId}`)
    } catch (ex) {
      setErr(ex.message)
    } finally {
      setBusy('')
      e.target.value = ''
    }
  }

  async function onXml(e) {
    const f = e.target.files?.[0]
    if (!f) return
    setBusy('xml')
    setErr('')
    try {
      const r = await api.importMusicXML(f)
      nav(`/editor/${r.projectId}`)
    } catch (ex) {
      setErr(ex.message)
    } finally {
      setBusy('')
      e.target.value = ''
    }
  }

  const sourceLabel = {
    manual: '手写',
    omr: '识谱',
    midi: 'MIDI',
    audio: '转录',
    ai: 'AI',
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <p className="eyebrow">My Projects</p>
          <h1 className="h1">我的工程</h1>
          <p className="sub">全部保存在本机数据库，随时可以导出 MIDI</p>
        </div>
        <div className="row wrap">
          <button className="btn" onClick={() => midiRef.current?.click()} disabled={busy === 'midi'}>
            {busy === 'midi' ? '导入中…' : '导入 MIDI'}
          </button>
          <button className="btn" onClick={() => xmlRef.current?.click()} disabled={busy === 'xml'}>
            {busy === 'xml' ? '导入中…' : '导入 MusicXML'}
          </button>
          <button className="btn btn-primary" onClick={newProject} disabled={busy === 'new'}>
            + 新建工程
          </button>
          <input ref={midiRef} type="file" accept=".mid,.midi" hidden onChange={onMidi} />
          <input ref={xmlRef} type="file" accept=".xml,.musicxml,.mxl" hidden onChange={onXml} />
        </div>
      </div>

      {err && <div className="alert alert-err">{err}</div>}

      <div className="grid grid-4 mb">
        <QuickCard
          icon="🎼"
          title="乐谱识别"
          desc="PNG/JPG/PDF 转可编辑工程"
          onClick={() => nav('/recognize')}
        />
        <QuickCard
          icon="🎧"
          title="音频转录"
          desc="MP3/WAV 提取音符"
          onClick={() => nav('/transcribe')}
        />
        <QuickCard
          icon="✨"
          title="AI 作曲"
          desc="一句话生成多轨作品"
          onClick={() => nav('/studio')}
        />
        <QuickCard
          icon="🌐"
          title="曲谱广场"
          desc="浏览和改编公开作品"
          onClick={() => nav('/square')}
        />
      </div>

      {loading ? (
        <div className="empty"><div className="empty-title">加载中…</div></div>
      ) : projects.length === 0 ? (
        <div className="card">
          <div className="empty">
            <div className="empty-icon">🎹</div>
            <div className="empty-title">还没有工程</div>
            <p className="small">新建一个空白工程，或者从乐谱/音频开始</p>
            <div className="row" style={{ justifyContent: 'center', marginTop: 16 }}>
              <button className="btn btn-primary" onClick={newProject}>新建工程</button>
              <Link className="btn btn-ghost" to="/recognize">从乐谱开始</Link>
            </div>
          </div>
        </div>
      ) : (
        <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
          <table className="table">
            <thead>
              <tr>
                <th>名称</th>
                <th>来源</th>
                <th>BPM</th>
                <th>拍号</th>
                <th>轨道</th>
                <th>音符</th>
                <th>时长</th>
                <th>更新时间</th>
                <th style={{ width: 150 }}></th>
              </tr>
            </thead>
            <tbody>
              {projects.map((p) => (
                <tr key={p.id}>
                  <td>
                    <Link to={`/editor/${p.id}`} style={{ fontWeight: 550 }}>
                      {p.name}
                    </Link>
                    {p.visibility === 'public' && (
                      <span className="badge badge-ok" style={{ marginLeft: 8 }}>已公开</span>
                    )}
                  </td>
                  <td>
                    <span className="badge">{sourceLabel[p.source] || p.source}</span>
                  </td>
                  <td className="mono">{Math.round(p.bpm)}</td>
                  <td className="mono">{p.time_sig}</td>
                  <td className="mono">{p.tracks}</td>
                  <td className="mono">{p.notes}</td>
                  <td className="mono">{fmtTime(p.durationSec)}</td>
                  <td className="small muted">
                    {new Date(p.updated_at * 1000).toLocaleString('zh-CN', {
                      month: '2-digit',
                      day: '2-digit',
                      hour: '2-digit',
                      minute: '2-digit',
                    })}
                  </td>
                  <td>
                    <div className="row" style={{ gap: 4 }}>
                      <button className="btn btn-sm" onClick={() => nav(`/editor/${p.id}`)}>
                        编辑
                      </button>
                      <button
                        className="btn btn-sm btn-ghost"
                        onClick={() => dup(p)}
                        disabled={busy === p.id}
                        title="复制一份"
                      >
                        复制
                      </button>
                      <button
                        className="btn btn-sm btn-danger"
                        onClick={() => del(p)}
                        disabled={busy === p.id}
                      >
                        删
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function QuickCard({ icon, title, desc, onClick }) {
  return (
    <button
      className="card"
      onClick={onClick}
      style={{ textAlign: 'left', cursor: 'pointer', transition: 'all .16s' }}
      onMouseEnter={(e) => {
        e.currentTarget.style.transform = 'translateY(-2px)'
        e.currentTarget.style.boxShadow = 'var(--shadow)'
      }}
      onMouseLeave={(e) => {
        e.currentTarget.style.transform = ''
        e.currentTarget.style.boxShadow = ''
      }}
    >
      <div style={{ fontSize: 22, marginBottom: 8 }}>{icon}</div>
      <div style={{ fontWeight: 580, fontSize: 14.5, marginBottom: 3 }}>{title}</div>
      <div className="small muted">{desc}</div>
    </button>
  )
}
