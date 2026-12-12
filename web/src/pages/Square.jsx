import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, fmtTime } from '../api.js'
import { useAuth } from '../store/auth.jsx'

export default function Square() {
  const [items, setItems] = useState([])
  const [q, setQ] = useState('')
  const [sort, setSort] = useState('hot')
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState('')
  const [favs, setFavs] = useState(new Set())
  const [busy, setBusy] = useState('')
  const nav = useNavigate()
  const { user } = useAuth()

  async function load(query = q, s = sort) {
    setLoading(true)
    try {
      const r = await api.square(query, s)
      setItems(r.items)
    } catch (e) {
      setErr(e.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
    api.listFavorites().then((r) => setFavs(new Set(r.items.map((i) => i.id)))).catch(() => {})
  }, [])

  async function fav(id) {
    try {
      const r = await api.toggleFavorite(id)
      const n = new Set(favs)
      if (r.favorited) n.add(id)
      else n.delete(id)
      setFavs(n)
    } catch (e) {
      setErr(e.message)
    }
  }

  async function useIt(id) {
    setBusy(id)
    try {
      const r = await api.duplicateProject(id)
      nav(`/editor/${r.id}`)
    } catch (e) {
      setErr(e.message)
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <p className="eyebrow">Open Scores</p>
          <h1 className="h1">曲谱广场</h1>
          <p className="sub">公开授权的作品 · 可以打开、改编、下载</p>
        </div>
        <div className="row">
          <input
            className="input"
            style={{ width: 220 }}
            placeholder="搜作品名 / 描述"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && load()}
          />
          <select
            className="select"
            style={{ width: 110 }}
            value={sort}
            onChange={(e) => { setSort(e.target.value); load(q, e.target.value) }}
          >
            <option value="hot">最新</option>
            <option value="name">按名称</option>
          </select>
          <button className="btn" onClick={() => load()}>搜索</button>
        </div>
      </div>

      {err && <div className="alert alert-err">{err}</div>}

      {loading ? (
        <div className="empty"><div className="empty-title">加载中…</div></div>
      ) : items.length === 0 ? (
        <div className="card">
          <div className="empty">
            <div className="empty-icon">🌐</div>
            <div className="empty-title">广场里还没有作品</div>
            <p className="small">
              在自己的工程里点「公开」，填上授权信息，就会出现在这里
            </p>
            <button className="btn btn-primary mt" onClick={() => nav('/')}>
              去我的工程
            </button>
          </div>
        </div>
      ) : (
        <div className="grid grid-3">
          {items.map((it) => (
            <div key={it.id} className="card" style={{ display: 'flex', flexDirection: 'column' }}>
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 600, fontSize: 15, marginBottom: 5 }} className="truncate">
                  {it.name}
                </div>
                {it.description && (
                  <p className="small muted truncate" style={{ margin: '0 0 8px' }}>
                    {it.description}
                  </p>
                )}
                <div className="row wrap" style={{ gap: 5 }}>
                  <span className="badge badge-brand">{Math.round(it.bpm)} BPM</span>
                  <span className="badge">{it.time_sig}</span>
                  <span className="badge">{it.tracks} 轨</span>
                  <span className="badge">{it.notes} 音符</span>
                </div>
                {it.license && (
                  <p className="small" style={{ margin: '9px 0 0', color: 'var(--fg-mute)' }}>
                    授权：{it.license}
                  </p>
                )}
              </div>
              <div className="row mt" style={{ gap: 6 }}>
                <button
                  className="btn btn-sm btn-primary"
                  onClick={() => useIt(it.id)}
                  disabled={busy === it.id}
                >
                  {busy === it.id ? '复制中…' : '拿来用'}
                </button>
                <button
                  className="btn btn-sm btn-ghost"
                  onClick={() => fav(it.id)}
                  title="收藏"
                >
                  {favs.has(it.id) ? '★' : '☆'}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="card mt">
        <h3 style={{ marginTop: 0, fontSize: 14.5 }}>关于授权</h3>
        <p className="small muted" style={{ margin: 0, lineHeight: 1.9 }}>
          本站只收录<strong>公有领域、开放授权（CC0/CC-BY）或作者本人上传</strong>的作品。
          每个作品卡片上都会显示授权信息。<br />
          公开别人的商业曲谱是有法律风险的，请自己把好关。
        </p>
      </div>
    </div>
  )
}
