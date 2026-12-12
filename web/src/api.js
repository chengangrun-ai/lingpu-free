// API 客户端：统一处理 token、错误、文件上传
const TOKEN_KEY = 'lp_token'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}
export function setToken(t) {
  if (t) localStorage.setItem(TOKEN_KEY, t)
  else localStorage.removeItem(TOKEN_KEY)
}

async function req(path, { method = 'GET', body, headers = {}, raw = false } = {}) {
  const token = getToken()
  const h = { ...headers }
  if (token) h.Authorization = `Bearer ${token}`
  if (body && !(body instanceof FormData)) {
    h['Content-Type'] = 'application/json'
    body = JSON.stringify(body)
  }

  const res = await fetch(path, { method, body, headers: h })
  if (raw) {
    if (!res.ok) throw await toError(res)
    return res
  }
  const text = await res.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = text
  }
  if (!res.ok) {
    const msg = (data && data.detail) || (data && data.message) || `请求失败 (${res.status})`
    const err = new Error(typeof msg === 'string' ? msg : JSON.stringify(msg))
    err.status = res.status
    err.data = data
    throw err
  }
  return data
}

async function toError(res) {
  const t = await res.text()
  try {
    const j = JSON.parse(t)
    const e = new Error(j.detail || j.message || `请求失败 (${res.status})`)
    e.status = res.status
    return e
  } catch {
    const e = new Error(t || `请求失败 (${res.status})`)
    e.status = res.status
    return e
  }
}

export const api = {
  get: (p) => req(p),
  post: (p, body) => req(p, { method: 'POST', body }),
  put: (p, body) => req(p, { method: 'PUT', body }),
  del: (p) => req(p, { method: 'DELETE' }),

  // 认证
  register: (username, password, display) =>
    req('/api/auth/register', { method: 'POST', body: { username, password, display } }),
  login: (username, password) =>
    req('/api/auth/login', { method: 'POST', body: { username, password } }),
  me: () => req('/api/auth/me'),
  health: () => req('/api/health'),

  // 工程
  listProjects: () => req('/api/projects'),
  getProject: (id) => req(`/api/projects/${id}`),
  createProject: (payload) => req('/api/projects', { method: 'POST', body: payload }),
  saveProject: (id, payload) => req(`/api/projects/${id}`, { method: 'PUT', body: payload }),
  deleteProject: (id) => req(`/api/projects/${id}`, { method: 'DELETE' }),
  duplicateProject: (id) => req(`/api/projects/${id}/duplicate`, { method: 'POST' }),
  publishProject: (id, license) =>
    req(`/api/projects/${id}/publish`, { method: 'POST', body: { license } }),
  unpublishProject: (id) => req(`/api/projects/${id}/unpublish`, { method: 'POST' }),

  // 导入导出
  exportMidiUrl: (id) => `/api/projects/${id}/export/midi?token=${getToken()}`,
  importMidi: (file) => {
    const fd = new FormData()
    fd.append('file', file)
    return req('/api/import/midi', { method: 'POST', body: fd })
  },
  importMusicXML: (file) => {
    const fd = new FormData()
    fd.append('file', file)
    return req('/api/import/musicxml', { method: 'POST', body: fd })
  },

  // 识谱
  omrRecognize: (files, name) => {
    const fd = new FormData()
    for (const f of files) fd.append('files', f)
    fd.append('name', name || '识谱工程')
    return req('/api/omr/recognize', { method: 'POST', body: fd })
  },

  // 音频
  transcribeAudio: (file, name, bpm) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('name', name || '音频转录')
    if (bpm) fd.append('bpm', String(bpm))
    return req('/api/audio/transcribe', { method: 'POST', body: fd })
  },

  // AI
  aiGenerate: (opts) => req('/api/ai/generate', { method: 'POST', body: opts }),
  aiRewriteRegion: (opts) => req('/api/ai/rewrite-region', { method: 'POST', body: opts }),
  aiRewriteTrack: (opts) => req('/api/ai/rewrite-track', { method: 'POST', body: opts }),
  aiHarmonize: (opts) => req('/api/ai/harmonize', { method: 'POST', body: opts }),
  aiStyle: (opts) => req('/api/ai/style', { method: 'POST', body: opts }),

  // 广场
  square: (q = '', sort = 'hot') =>
    req(`/api/square?q=${encodeURIComponent(q)}&sort=${sort}`),
  toggleFavorite: (id) => req(`/api/favorites/${id}`, { method: 'POST' }),
  listFavorites: () => req('/api/favorites'),
  comments: (id) => req(`/api/projects/${id}/comments`),
  addComment: (id, body) =>
    req(`/api/projects/${id}/comments`, { method: 'POST', body: { body } }),
}

export function fmtTime(sec) {
  if (!sec || sec < 0) sec = 0
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${m}:${String(s).padStart(2, '0')}`
}

export function midiNoteName(pitch) {
  const names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
  const oct = Math.floor(pitch / 12) - 1
  return names[pitch % 12] + oct
}
