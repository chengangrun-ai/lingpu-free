/**
 * 练琴模式：下落音符 + 键盘 + 实时打分
 * 参照原版 lingpu 的 falling-notes 设计：
 *  - 音符从上方落下，判定线在底部
 *  - 支持键盘按键演奏
 *  - 实时判定 Perfect / Good / Miss
 *  - 连击、准确率统计
 */
import { synth, noteName, isBlackKey } from './rollEngine.js'

export const JUDGE = {
  PERFECT: { label: 'PERFECT', color: '#10a166', score: 100, window: 0.09 },
  GOOD: { label: 'GOOD', color: '#5868af', score: 60, window: 0.16 },
  OK: { label: 'OK', color: '#c98209', score: 30, window: 0.24 },
  MISS: { label: 'MISS', color: '#c0392b', score: 0, window: Infinity },
}

/** 键盘 → MIDI 音高映射（两个八度，Z-M 低八度，Q-U 高八度） */
export const KEY_MAP = {
  // 低八度（C4-B4）
  z: 60, s: 61, x: 62, d: 63, c: 64, v: 65, g: 66, b: 67, h: 68, n: 69, j: 70, m: 71,
  // 高八度（C5-B5）
  q: 72, '2': 73, w: 74, '3': 75, e: 76, r: 77, '5': 78, t: 79,
  '6': 80, y: 81, '7': 82, u: 83,
  // 更高（C6-E6）
  i: 84, '9': 85, o: 86, '0': 87, p: 88,
  // 低八度延伸（C3-F3）
  ',': 48, l: 49, '.': 50, ';': 51, '/': 52,
}

export const KEY_LAYOUT = [
  { key: 'z', midi: 60 }, { key: 's', midi: 61 }, { key: 'x', midi: 62 },
  { key: 'd', midi: 63 }, { key: 'c', midi: 64 }, { key: 'v', midi: 65 },
  { key: 'g', midi: 66 }, { key: 'b', midi: 67 }, { key: 'h', midi: 68 },
  { key: 'n', midi: 69 }, { key: 'j', midi: 70 }, { key: 'm', midi: 71 },
  { key: 'q', midi: 72 }, { key: '2', midi: 73 }, { key: 'w', midi: 74 },
  { key: '3', midi: 75 }, { key: 'e', midi: 76 }, { key: 'r', midi: 77 },
  { key: '5', midi: 78 }, { key: 't', midi: 79 }, { key: '6', midi: 80 },
  { key: 'y', midi: 81 }, { key: '7', midi: 82 }, { key: 'u', midi: 83 },
]

/**
 * 从工程数据生成下落音符列表
 * 每条：{ pitch, startSec, durSec, hit: false, judged: null }
 */
export function buildFallingNotes(data, opts = {}) {
  const trackFilter = opts.trackIndex
  const bpm = data.bpm || 120
  const spb = 60 / bpm

  const tracks = trackFilter != null
    ? [data.tracks[trackFilter]].filter(Boolean)
    : (data.tracks || [])

  const notes = []
  for (const tr of tracks) {
    if (tr.muted) continue
    for (const n of tr.notes || []) {
      notes.push({
        pitch: n.pitch,
        startSec: n.start * spb,
        durSec: Math.max(0.08, n.dur * spb),
        vel: n.vel || 96,
        trackName: tr.name,
        hit: false,
        judged: null,
        judgeTime: 0,
      })
    }
  }
  notes.sort((a, b) => a.startSec - b.startSec || a.pitch - b.pitch)

  // 计算需要的键盘范围
  const pitches = notes.map((n) => n.pitch)
  const minP = Math.max(36, Math.min(...pitches) - 2)
  const maxP = Math.min(96, Math.max(...pitches) + 2)

  return { notes, minPitch: minP, maxPitch: maxP, bpm, durationSec: notes.length ? notes[notes.length - 1].startSec + 1 : 0 }
}

/** 判定 */
export function judge(hitSec, noteSec) {
  const dt = Math.abs(hitSec - noteSec)
  if (dt <= JUDGE.PERFECT.window) return 'PERFECT'
  if (dt <= JUDGE.GOOD.window) return 'GOOD'
  if (dt <= JUDGE.OK.window) return 'OK'
  return 'MISS'
}

/** 难度预设 */
export const DIFFICULTY = {
  easy: { label: '简单', speed: 0.6, windowScale: 1.6 },
  normal: { label: '普通', speed: 1.0, windowScale: 1.0 },
  hard: { label: '困难', speed: 1.6, windowScale: 0.7 },
}

/** 统计结果 */
export function summarize(results) {
  const total = results.length
  const counts = { PERFECT: 0, GOOD: 0, OK: 0, MISS: 0 }
  let maxCombo = 0
  let combo = 0
  let score = 0
  for (const r of results) {
    counts[r] = (counts[r] || 0) + 1
    if (r === 'MISS') { combo = 0 } else { combo++; maxCombo = Math.max(maxCombo, combo) }
    score += JUDGE[r]?.score || 0
  }
  const accuracy = total ? ((counts.PERFECT * 1 + counts.GOOD * 0.7 + counts.OK * 0.4) / total) * 100 : 0
  return { total, counts, maxCombo, score, accuracy: Math.round(accuracy * 10) / 10 }
}
