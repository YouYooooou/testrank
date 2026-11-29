import { useCallback, useEffect, useRef, useState } from 'react'
import { request } from './api'

/** Poll serially, retaining the last result through a temporary network error. */
export function usePolling<T>(url: string, revision: number, keepPolling: (data: T) => boolean) {
  const [state, setState] = useState<{ data: T | null; loading: boolean; error: string | null }>({
    data: null, loading: true, error: null,
  })
  const [cycle, setCycle] = useState(0)
  const generation = useRef(0)
  const controller = useRef<AbortController | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const data = useRef<T | null>(null)
  const previousUrl = useRef(url)

  const pause = useCallback(() => {
    generation.current += 1
    controller.current?.abort()
    if (timer.current !== null) clearTimeout(timer.current)
    timer.current = null
  }, [])
  const refresh = useCallback(() => setCycle(value => value + 1), [])
  const replace = useCallback((value: T) => {
    pause()
    data.current = value
    setState({ data: value, loading: false, error: null })
    refresh()
  }, [pause, refresh])

  useEffect(() => {
    let mounted = true
    pause()
    if (previousUrl.current !== url) {
      previousUrl.current = url
      data.current = null
    }
    setState(previous => ({ data: data.current, loading: data.current === null, error: previous.error }))

    const load = async () => {
      const token = ++generation.current
      const current = new AbortController()
      controller.current = current
      try {
        const value = await request<T>(url, { signal: current.signal })
        if (!mounted || current.signal.aborted || token !== generation.current) return
        data.current = value
        setState({ data: value, loading: false, error: null })
      } catch (error) {
        if (!mounted || current.signal.aborted || token !== generation.current) return
        setState({ data: data.current, loading: false, error: error instanceof Error ? error.message : 'Le suivi est indisponible.' })
      } finally {
        if (mounted && !current.signal.aborted && token === generation.current
            && data.current !== null && keepPolling(data.current)) {
          timer.current = setTimeout(() => { void load() }, 2000)
        }
      }
    }
    void load()
    return () => { mounted = false; pause() }
  }, [url, revision, cycle, keepPolling, pause])

  return { ...state, pause, refresh, replace }
}
