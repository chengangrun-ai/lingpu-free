import { useState } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { useAuth } from '../store/auth.jsx'

export default function Login() {
  const [mode, setMode] = useState('login')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [display, setDisplay] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const { login, register } = useAuth()
  const nav = useNavigate()
  const loc = useLocation()
  const from = loc.state?.from || '/'

  async function submit(e) {
    e.preventDefault()
    setErr('')
    setBusy(true)
    try {
      if (mode === 'login') await login(username.trim(), password)
      else await register(username.trim(), password, display.trim() || username.trim())
      nav(from, { replace: true })
    } catch (ex) {
      setErr(ex.message || '操作失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'grid',
        placeItems: 'center',
        padding: 20,
        background:
          'radial-gradient(900px 500px at 20% 10%, rgba(88,104,175,0.09), transparent 60%), radial-gradient(700px 460px at 85% 90%, rgba(123,139,212,0.08), transparent 60%), var(--bg)',
      }}
    >
      <div style={{ width: '100%', maxWidth: 400 }}>
        <div className="center mb" style={{ marginBottom: 26 }}>
          <div
            className="brand-mark"
            style={{ width: 48, height: 48, fontSize: 22, margin: '0 auto 12px' }}
          >
            灵
          </div>
          <h1 className="h1" style={{ fontSize: 23 }}>灵谱自由版</h1>
          <p className="sub">本地运行的免费 AI 音乐工作台</p>
        </div>

        <div className="card" style={{ padding: 24 }}>
          <div className="row mb" style={{ gap: 0, background: 'var(--bg-sub)', borderRadius: 10, padding: 3 }}>
            <button
              className="btn"
              style={{
                flex: 1,
                background: mode === 'login' ? 'var(--bg-elev)' : 'transparent',
                boxShadow: mode === 'login' ? 'var(--shadow)' : 'none',
              }}
              onClick={() => { setMode('login'); setErr('') }}
            >
              登录
            </button>
            <button
              className="btn"
              style={{
                flex: 1,
                background: mode === 'register' ? 'var(--bg-elev)' : 'transparent',
                boxShadow: mode === 'register' ? 'var(--shadow)' : 'none',
              }}
              onClick={() => { setMode('register'); setErr('') }}
            >
              注册
            </button>
          </div>

          {err && <div className="alert alert-err">{err}</div>}

          <form onSubmit={submit}>
            <div className="field">
              <label className="label">用户名</label>
              <input
                className="input"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="3-32 个字符"
                autoComplete="username"
                required
              />
            </div>

            {mode === 'register' && (
              <div className="field">
                <label className="label">昵称（可选）</label>
                <input
                  className="input"
                  value={display}
                  onChange={(e) => setDisplay(e.target.value)}
                  placeholder="显示名称"
                />
              </div>
            )}

            <div className="field">
              <label className="label">密码</label>
              <input
                className="input"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="至少 6 位"
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                required
              />
            </div>

            <button
              className="btn btn-primary btn-lg"
              style={{ width: '100%', marginTop: 6 }}
              disabled={busy}
            >
              {busy ? '处理中…' : mode === 'login' ? '登录' : '创建账号'}
            </button>
          </form>

          <p className="small muted center" style={{ marginTop: 16, marginBottom: 0 }}>
            账号只存在这台电脑上 · 数据不出本机
          </p>
        </div>
      </div>
    </div>
  )
}
