import { useEffect, useRef, useState } from 'react'
import { loadCaptures } from './api'
import type { Capture } from './types'

export function useCaptures() {
  const [captures, setCaptures] = useState<Capture[]>([])
  const [loaded, setLoaded] = useState(false)
  const [offline, setOffline] = useState(false)
  const revision = useRef(0)

  useEffect(() => {
    const controller = new AbortController()
    let next: ReturnType<typeof setTimeout>

    async function poll() {
      const current = ++revision.current
      try {
        const data = await loadCaptures(controller.signal)
        if (controller.signal.aborted || current !== revision.current) return
        setCaptures(data)
        setLoaded(true)
        setOffline(false)
      } catch {
        if (!controller.signal.aborted && current === revision.current) setOffline(true)
      } finally {
        if (!controller.signal.aborted) next = setTimeout(poll, 1_800)
      }
    }

    void poll()
    return () => {
      controller.abort()
      clearTimeout(next)
    }
  }, [])

  function upsert(capture: Capture) {
    revision.current += 1
    setCaptures(previous => [
      ...previous.filter(item => item.id !== capture.id), capture,
    ].sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id)))
    setLoaded(true)
    setOffline(false)
  }

  return { captures, loaded, offline, upsert }
}
