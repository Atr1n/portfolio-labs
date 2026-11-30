import { useId } from 'react'
import { Check, CircleAlert, LoaderCircle, RotateCw } from 'lucide-react'
import type { Capture, Draft } from './types'
import { eventLabels, eventTypes } from './types'

interface Props {
  capture: Capture
  draft: Draft
  dirty: boolean
  stale: boolean
  busy: boolean
  onChange: (draft: Draft) => void
  onSave: (approve: boolean) => void
  onRetry: () => void
  onReload: () => void
  onRebase: () => void
}

export function ReviewForm({
  capture, draft, dirty, stale, busy, onChange, onSave, onRetry, onReload, onRebase,
}: Props) {
  const readonly = Boolean(capture.reviewed_at)
  const processing = capture.job_status === 'queued' || capture.job_status === 'running'
  const badRange = Boolean(draft.starts_on && draft.ends_on && draft.starts_on > draft.ends_on)
  const complete = Boolean(draft.title?.trim() && draft.game?.trim() && draft.event_type && draft.starts_on && draft.ends_on)
  const dateErrorId = useId()
  const eventTypeId = useId()
  const report = readonly
    ? { tone: 'green', icon: Check, title: 'Published to calendar', detail: 'This review is approved.' }
    : capture.job_status === 'failed'
      ? { tone: 'rose', icon: CircleAlert, title: 'Extraction failed', detail: capture.job_error }
      : processing
        ? { tone: 'blue', icon: LoaderCircle, title: 'Extracting fields', detail: 'You can enter details while the job runs.' }
        : capture.suggestion
          ? { tone: 'violet', icon: Check, title: 'Draft extracted', detail: 'Check the fields against the capture.' }
          : { tone: 'amber', icon: CircleAlert, title: 'Manual review needed', detail: 'Enter event details from the screenshot.' }
  const ReportIcon = report.icon

  return (
    <section className="panel review-panel" aria-labelledby="review-heading">
      <div className="panel-heading">
        <div><h2 id="review-heading">Event details</h2><p>Verify before publishing to calendar.</p></div>
      </div>
      <div className="review-body">
        <div className="review-report" data-tone={report.tone} role="status">
          <ReportIcon className={processing && !readonly ? 'spin' : undefined} size={18} />
          <div><strong>{report.title}</strong><p>{report.detail}</p></div>
        </div>

        {stale && (
          <div className="conflict" role="status">
            <p>{readonly ? 'A reviewer already approved this event.' : 'A newer version of this review is available.'}</p>
            <div className="button-row">
              <button type="button" className="button small" disabled={busy} onClick={onReload}>Load latest</button>
              {!readonly && <button type="button" className="button small" disabled={busy} onClick={onRebase}>Keep my edits</button>}
            </div>
          </div>
        )}

        {!readonly && capture.job_status === 'failed' &&
          <button className="button small retry-button" type="button" disabled={busy} onClick={onRetry}>
            <RotateCw size={15} /> Retry extraction
          </button>}

        <form id="event-review" onSubmit={event => { event.preventDefault(); onSave(true) }}>
          <fieldset disabled={busy || readonly}>
            <label>
              Event name
              <input value={draft.title ?? ''} maxLength={120} required
                onChange={event => onChange({ ...draft, title: event.target.value })} placeholder="e.g. Skybreak Clash" />
            </label>
            <label>
              Game
              <input value={draft.game ?? ''} maxLength={80} required
                onChange={event => onChange({ ...draft, game: event.target.value })} placeholder="e.g. Aether Arena" />
            </label>
            <div className="field">
              <label htmlFor={eventTypeId}>Event type</label>
              <select id={eventTypeId} value={draft.event_type ?? ''} required
                onChange={event => onChange({ ...draft, event_type: event.target.value as Draft['event_type'] || null })}>
                <option value="">Choose a type</option>
                {eventTypes.map(type => <option key={type} value={type}>{eventLabels[type]}</option>)}
              </select>
            </div>
            <div className="date-fields">
              <label>
                Starts on
                <input type="date" min="0001-01-01" max="9999-12-31" value={draft.starts_on ?? ''} required
                  onChange={event => onChange({ ...draft, starts_on: event.target.value || null })} />
              </label>
              <label>
                Ends on
                <input type="date" min="0001-01-01" max="9999-12-31" value={draft.ends_on ?? ''} required
                  aria-invalid={badRange || undefined} aria-describedby={badRange ? dateErrorId : undefined}
                  onChange={event => onChange({ ...draft, ends_on: event.target.value || null })} />
              </label>
            </div>
            {badRange && <p id={dateErrorId} className="field-error">The end date must be on or after the start date.</p>}
            <label>
              <span>Reward <small>optional</small></span>
              <textarea value={draft.reward ?? ''} maxLength={240} rows={2}
                onChange={event => onChange({ ...draft, reward: event.target.value })} />
            </label>
          </fieldset>
        </form>
      </div>
      {!readonly && (
        <div className="review-actions">
          <button className="button" type="button" disabled={!dirty || stale || busy || badRange} onClick={() => onSave(false)}>Save draft</button>
          <button className="button primary" form="event-review" type="submit" disabled={!complete || stale || busy || badRange}>
            {busy ? <LoaderCircle className="spin" size={17} /> : <Check size={17} />} Approve event
          </button>
        </div>
      )}
    </section>
  )
}
