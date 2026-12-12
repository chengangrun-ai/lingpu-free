import { useCallback, useRef, useState } from 'react'

/**
 * 撤销/重做历史。
 * 连续快速改动（比如拖动音符）会合并成一步，避免历史被刷爆。
 *
 * 返回 [value, setValue, undo, redo, canUndo, canRedo, resetHistory]
 */
export function useHistory(initial = null, max = 80) {
  const [value, setValueState] = useState(initial)
  const [canUndo, setCanUndo] = useState(false)
  const [canRedo, setCanRedo] = useState(false)

  const past = useRef([])
  const future = useRef([])
  const current = useRef(initial)
  const pendingSnapshot = useRef(null)
  const flushTimer = useRef(null)

  const sync = useCallback(() => {
    setCanUndo(past.current.length > 0)
    setCanRedo(future.current.length > 0)
  }, [])

  /** 把挂起的快照落进历史栈 */
  const flush = useCallback(() => {
    if (pendingSnapshot.current !== null) {
      past.current.push(pendingSnapshot.current)
      if (past.current.length > max) past.current.shift()
      future.current = []
      pendingSnapshot.current = null
      sync()
    }
  }, [max, sync])

  const setValue = useCallback(
    (next, opts = {}) => {
      const resolved = typeof next === 'function' ? next(current.current) : next
      if (resolved === current.current) return

      if (!opts.silent) {
        // 第一次改动时记下"改之前"的状态
        if (pendingSnapshot.current === null) {
          pendingSnapshot.current = current.current
        }
        if (flushTimer.current) clearTimeout(flushTimer.current)
        // 350ms 内没有新改动，就把这串合并成一步
        flushTimer.current = setTimeout(() => {
          flush()
          flushTimer.current = null
        }, 350)
      }

      current.current = resolved
      setValueState(resolved)
      sync()
    },
    [flush, sync],
  )

  const undo = useCallback(() => {
    // 先把还没落的改动落下来，否则撤销会丢步
    if (flushTimer.current) {
      clearTimeout(flushTimer.current)
      flushTimer.current = null
    }
    flush()
    if (past.current.length === 0) return null
    const prev = past.current.pop()
    future.current.push(current.current)
    current.current = prev
    sync()
    return prev
  }, [flush, sync])

  const redo = useCallback(() => {
    if (future.current.length === 0) return null
    const next = future.current.pop()
    past.current.push(current.current)
    current.current = next
    sync()
    return next
  }, [sync])

  const resetHistory = useCallback(
    (v) => {
      current.current = v
      past.current = []
      future.current = []
      pendingSnapshot.current = null
      if (flushTimer.current) {
        clearTimeout(flushTimer.current)
        flushTimer.current = null
      }
      setValueState(v)
      sync()
    },
    [sync],
  )

  return [value, setValue, undo, redo, canUndo, canRedo, resetHistory]
}
