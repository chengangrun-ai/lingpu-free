import { Routes, Route, Navigate, useLocation, Link } from 'react-router-dom'
import { useAuth } from './store/auth.jsx'
import Login from './pages/Login.jsx'
import Dashboard from './pages/Dashboard.jsx'
import Editor from './pages/Editor.jsx'
import Recognize from './pages/Recognize.jsx'
import Transcribe from './pages/Transcribe.jsx'
import Studio from './pages/Studio.jsx'
import Square from './pages/Square.jsx'
import Health from './pages/Health.jsx'
import TestScore from './pages/TestScore.jsx'

function TopBar() {
  const { user } = useAuth()
  const loc = useLocation()
  const navs = [
    { to: '/', label: '我的工程' },
    { to: '/recognize', label: '乐谱识别' },
    { to: '/transcribe', label: '音频转录' },
    { to: '/studio', label: 'AI 作曲' },
    { to: '/square', label: '曲谱广场' },
  ]
  return (
    <header className="topbar">
      <Link to="/" className="brand">
        <span className="brand-mark">灵</span>
        灵谱自由版
        <span className="brand-sub">LOCAL</span>
      </Link>
      <nav className="nav">
        {navs.map((n) => (
          <Link
            key={n.to}
            to={n.to}
            className={
              'nav-link' +
              (loc.pathname === n.to ||
              (n.to !== '/' && loc.pathname.startsWith(n.to))
                ? ' active'
                : '')
            }
          >
            {n.label}
          </Link>
        ))}
        <Link to="/health" className={'nav-link' + (loc.pathname === '/health' ? ' active' : '')}>
          状态
        </Link>
      </nav>
      <div className="spacer" />
      {user && (
        <div className="user-chip">
          <span className="avatar">{(user.display || user.username || '?')[0]}</span>
          <span>{user.display || user.username}</span>
        </div>
      )}
    </header>
  )
}

function Protected({ children }) {
  const { user, loading } = useAuth()
  const loc = useLocation()
  if (loading) {
    return <div className="empty"><div className="empty-title">加载中…</div></div>
  }
  if (!user) {
    return <Navigate to="/login" state={{ from: loc.pathname }} replace />
  }
  return children
}

export default function App() {
  const loc = useLocation()
  const isEditor = loc.pathname.startsWith('/editor')

  return (
    <>
      {!isEditor && <TopBar />}
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/" element={<Protected><Dashboard /></Protected>} />
        <Route path="/editor/:id" element={<Protected><Editor /></Protected>} />
        <Route path="/recognize" element={<Protected><Recognize /></Protected>} />
        <Route path="/transcribe" element={<Protected><Transcribe /></Protected>} />
        <Route path="/studio" element={<Protected><Studio /></Protected>} />
        <Route path="/square" element={<Protected><Square /></Protected>} />
        <Route path="/health" element={<Health />} />
        <Route path="/test-score" element={<Protected><TestScore /></Protected>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  )
}
