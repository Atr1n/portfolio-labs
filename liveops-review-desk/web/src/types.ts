export const eventTypes = ['tournament', 'season', 'offer', 'challenge'] as const
export type EventType = (typeof eventTypes)[number]
export const eventLabels: Record<EventType, string> = {
  tournament: 'Tournament',
  season: 'Season',
  offer: 'Limited offer',
  challenge: 'Challenge',
}

export interface Draft {
  title: string | null
  game: string | null
  event_type: EventType | null
  starts_on: string | null
  ends_on: string | null
  reward: string | null
}

export interface Capture {
  id: string
  filename: string
  created_at: string
  draft: Draft
  suggestion: Draft | null
  version: number
  reviewed_at: string | null
  job_status: 'queued' | 'running' | 'ready' | 'failed'
  attempts: number
  job_error: string | null
}

export function captureName(capture: Capture) {
  return capture.draft.title ?? capture.filename.replace(/\.[^.]+$/, '').replace(/[-_]/g, ' ')
}

export function captureStatus(capture: Capture) {
  if (capture.reviewed_at) return { label: 'Approved', tone: 'green' }
  switch (capture.job_status) {
    case 'running': return { label: 'Extracting', tone: 'blue' }
    case 'queued': return { label: 'Queued', tone: 'blue' }
    case 'failed': return { label: 'Extraction failed', tone: 'rose' }
    case 'ready': return { label: 'Needs review', tone: 'amber' }
  }
}
