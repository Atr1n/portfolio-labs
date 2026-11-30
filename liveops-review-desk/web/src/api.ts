import type { Capture, Draft } from './types'

export class ApiError extends Error {
  constructor(readonly status: number, message: string, readonly current?: Capture) {
    super(message)
  }
}

async function getJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  const timeout = AbortSignal.timeout(10_000)
  const signal = options.signal ? AbortSignal.any([timeout, options.signal]) : timeout
  const response = await fetch(path, { ...options, signal, cache: 'no-store' })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    const detail = body?.detail
    const message = typeof detail === 'string' ? detail : detail?.[0]?.msg
    throw new ApiError(response.status, message ?? 'The request could not be completed.', body?.current)
  }
  return response.json() as Promise<T>
}

export const loadCaptures = (signal: AbortSignal) => getJson<Capture[]>('/api/captures', { signal })

export function uploadCapture(file: File) {
  const query = new URLSearchParams({ filename: file.name })
  return getJson<{ capture: Capture; created: boolean }>(
    `/api/captures?${query}`, { method: 'POST', body: file },
  )
}

export function saveReview(captureId: string, version: number, draft: Draft, approve: boolean) {
  return getJson<Capture>(`/api/captures/${captureId}/review`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ version, draft, approve }),
  })
}

export const retryExtraction = (captureId: string) =>
  getJson<Capture>(`/api/captures/${captureId}/retry`, { method: 'POST' })

export const imageUrl = (captureId: string) => `/api/captures/${captureId}/image`
