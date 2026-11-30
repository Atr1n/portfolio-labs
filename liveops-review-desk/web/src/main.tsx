import { StrictMode, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import type { ChangeEvent } from 'react'
import {
  ArrowUpRight, CalendarDays, ChevronRight, CircleAlert, Image, Images, Layers3, LoaderCircle,
  Search, Upload, X,
} from 'lucide-react'
import { ApiError, imageUrl, retryExtraction, saveReview, uploadCapture } from './api'
import { Calendar } from './Calendar'
import { ReviewForm } from './ReviewForm'
import { captureName, captureStatus } from './types'
import type { Capture, Draft } from './types'
import { useCaptures } from './useCaptures'
import './styles.css'

const filters = ['All', 'Needs review', 'Approved'] as const
type Filter = (typeof filters)[number]
type View = 'queue' | 'calendar'
interface Edit { version: number; draft: Draft; conflicted?: boolean }
interface Message { text: string; error?: boolean }

function Queue({
  captures, selectedId, onSelect,
}: {
  captures: Capture[]
  selectedId: string | undefined
  onSelect: (id: string) => void
}) {
  const [filter, setFilter] = useState<Filter>('All')
  const [query, setQuery] = useState('')
  const search = query.trim().toLowerCase()
  const shown = captures.filter(capture => {
    if (filter === 'Approved' && !capture.reviewed_at) return false
    if (filter === 'Needs review' && capture.reviewed_at) return false
    return [captureName(capture), capture.draft.game, capture.filename]
      .some(value => value?.toLowerCase().includes(search))
  })

  return (
    <aside className="panel queue-panel" aria-labelledby="queue-heading">
      <div className="panel-heading">
        <div><h2 id="queue-heading">Review queue</h2><p>{captures.length} {captures.length === 1 ? 'capture' : 'captures'}</p></div>
        <Images className="muted-icon" size={19} />
      </div>
      <div className="queue-search">
        <label className="search-field">
          <Search size={16} />
          <input aria-label="Search captures" placeholder="Search captures" value={query} onChange={event => setQuery(event.target.value)} />
        </label>
        <div className="filters" aria-label="Filter captures">
          {filters.map(option => (
            <button type="button" key={option} aria-pressed={filter === option} onClick={() => setFilter(option)}>{option}</button>
          ))}
        </div>
      </div>
      <ul className="capture-list">
        {shown.map(capture => {
          const status = captureStatus(capture)
          return (
            <li key={capture.id}>
              <button type="button" className="capture-item" aria-current={capture.id === selectedId ? 'true' : undefined}
                onClick={() => onSelect(capture.id)}>
                <img src={imageUrl(capture.id)} alt="" loading="lazy" />
                <span className="capture-copy">
                  <strong>{captureName(capture)}</strong>
                  <span className="capture-game">{capture.draft.game ?? capture.filename}</span>
                  <span className="status-label" data-tone={status.tone}><i />{status.label}</span>
                </span>
                <ChevronRight size={16} className="item-chevron" />
              </button>
            </li>
          )
        })}
      </ul>
      {shown.length === 0 && <p className="queue-empty">{captures.length ? 'No matching captures.' : 'Uploaded captures will appear here.'}</p>}
    </aside>
  )
}

function Evidence({ capture }: { capture: Capture }) {
  return (
    <section className="panel evidence-panel" aria-labelledby="evidence-heading">
      <div className="panel-heading">
        <div>
          <h2 id="evidence-heading">Source screenshot</h2>
          <p className="filename" title={capture.filename}>{capture.filename}</p>
        </div>
        <a className="icon-button original-link" href={imageUrl(capture.id)} target="_blank" rel="noreferrer" aria-label="Open original screenshot">
          <ArrowUpRight size={19} />
        </a>
      </div>
      <div className="evidence-canvas">
        <img src={imageUrl(capture.id)} alt={`Original game capture: ${captureName(capture)}`} />
      </div>
    </section>
  )
}

function messageFor(error: unknown, fallback: string) {
  return error instanceof ApiError ? error.message : fallback
}

function App() {
  const { captures, loaded, offline, upsert } = useCaptures()
  const fileInput = useRef<HTMLInputElement>(null)
  const [view, setView] = useState<View>('queue')
  const [selectedId, setSelectedId] = useState<string>()
  const [edits, setEdits] = useState<Record<string, Edit>>({})
  const [busy, setBusy] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [message, setMessage] = useState<Message>()
  const capture = captures.find(item => item.id === selectedId) ?? captures[0]
  const edit = capture ? edits[capture.id] : undefined
  const stale = Boolean(edit && (edit.conflicted || capture?.reviewed_at || capture?.version !== edit.version))
  const name = view === 'queue' ? 'Screenshot review' : 'Event calendar'

  function select(id: string) {
    setSelectedId(id)
    setView('queue')
    setMessage(undefined)
  }

  function removeEdit(id: string) {
    setEdits(previous => {
      const next = { ...previous }
      delete next[id]
      return next
    })
  }

  async function onUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file || uploading) return
    setMessage(undefined)
    if (file.size > 8 * 1024 * 1024) {
      setMessage({ text: 'The maximum screenshot size is 8 MB.', error: true })
      return
    }

    setUploading(true)
    try {
      const { capture: item, created } = await uploadCapture(file)
      upsert(item)
      select(item.id)
      setMessage({ text: created ? 'Screenshot added to the queue.' : 'This screenshot is already in the queue.' })
    } catch (error) {
      setMessage({ text: messageFor(error, 'Upload could not be completed. Try again.'), error: true })
    } finally {
      setUploading(false)
    }
  }

  async function submit(approve: boolean) {
    if (!capture || busy || stale || capture.reviewed_at) return
    const values = edit?.draft ?? capture.draft
    setBusy(true)
    setMessage(undefined)
    try {
      upsert(await saveReview(capture.id, edit?.version ?? capture.version, values, approve))
      removeEdit(capture.id)
      setMessage({ text: approve ? 'Event published to the calendar.' : 'Draft saved.' })
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        if (error.current) upsert(error.current)
        setEdits(previous => ({
          ...previous, [capture.id]: { version: edit?.version ?? capture.version, draft: values, conflicted: true },
        }))
      }
      setMessage({ text: messageFor(error, 'The save could not be confirmed. Try again.'), error: true })
    } finally {
      setBusy(false)
    }
  }

  async function retry() {
    if (!capture || busy) return
    setBusy(true)
    setMessage(undefined)
    try {
      upsert(await retryExtraction(capture.id))
    } catch (error) {
      setMessage({ text: messageFor(error, 'Extraction could not be retried.'), error: true })
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <header className="site-header">
        <div className="topbar">
          <div className="brand">
            <span className="brand-icon"><Layers3 size={21} /></span>
            <span>LiveOps <strong>Review Desk</strong></span>
          </div>
          <nav aria-label="Workspace">
            <button type="button" aria-current={view === 'queue' ? 'page' : undefined} onClick={() => setView('queue')}><Images size={17} /> Review queue</button>
            <button type="button" aria-current={view === 'calendar' ? 'page' : undefined} onClick={() => setView('calendar')}><CalendarDays size={17} /> Calendar</button>
          </nav>
          <button className="button primary upload" type="button" disabled={uploading} onClick={() => fileInput.current?.click()}>
            {uploading ? <LoaderCircle className="spin" size={17} /> : <Upload size={17} />}
            {uploading ? 'Uploading…' : 'Upload screenshot'}
          </button>
          <input type="file" accept="image/png,image/jpeg,image/webp" ref={fileInput} onChange={onUpload} hidden />
        </div>
      </header>
      <main className="workspace">
        <div className="page-heading">
          <h1>{name}</h1>
          <p>{view === 'queue' ? 'Check game captures and publish verified events.' : 'Track approved events across your games.'}</p>
        </div>
        {offline && <div className="banner error" role="status"><CircleAlert size={17} /> Cannot reach the API. Reconnecting…</div>}
        {message && <div className={`banner ${message.error ? 'error' : ''}`} role="status">
          {message.text}
          <button className="icon-button" type="button" aria-label="Dismiss message" onClick={() => setMessage(undefined)}><X size={17} /></button>
        </div>}
        {!loaded ? (
          <div className="panel splash" role="status">
            <LoaderCircle className="spin" size={25} /><h2>{offline ? 'Waiting for the API' : 'Loading captures'}</h2>
          </div>
        ) : view === 'calendar' ? (
          <Calendar captures={captures} onOpen={select} />
        ) : (
          <div className="desk">
            <Queue captures={captures} selectedId={capture?.id} onSelect={select} />
            {capture ? (
              <>
                <Evidence capture={capture} />
                <ReviewForm capture={capture} draft={capture.reviewed_at ? capture.draft : edit?.draft ?? capture.draft}
                  dirty={Boolean(edit)} stale={stale} busy={busy}
                  onChange={draft => setEdits(previous => ({
                    ...previous,
                    [capture.id]: {
                      version: previous[capture.id]?.version ?? capture.version,
                      conflicted: previous[capture.id]?.conflicted,
                      draft,
                    },
                  }))}
                  onSave={submit}
                  onRetry={retry}
                  onReload={() => removeEdit(capture.id)}
                  onRebase={() => edit && setEdits(previous => ({
                    ...previous, [capture.id]: { version: capture.version, draft: edit.draft },
                  }))} />
              </>
            ) : (
              <section className="panel splash no-capture">
                <Image size={28} /><h2>No captures yet</h2>
                <p>Upload a PNG, JPEG or WebP screenshot to start a review.</p>
              </section>
            )}
          </div>
        )}
        <footer className="workspace-footer">Demo extraction fills fields for the built-in samples. Uploaded screenshots are available for manual review.</footer>
      </main>
    </>
  )
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
