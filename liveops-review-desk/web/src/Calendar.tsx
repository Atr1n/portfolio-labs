import { useState } from 'react'
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react'
import type { Capture } from './types'
import { captureName, eventLabels } from './types'

const monthFormatter = new Intl.DateTimeFormat('en', { month: 'long', year: 'numeric', timeZone: 'UTC' })
const dayFormatter = new Intl.DateTimeFormat('en', { dateStyle: 'full', timeZone: 'UTC' })
const weekdays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

const toIso = (day: Date) => day.toISOString().slice(0, 10)
const fromIso = (day: string) => new Date(`${day}T00:00:00Z`)

function translatedDay(day: Date, amount: number) {
  const copy = new Date(day)
  copy.setUTCDate(copy.getUTCDate() + amount)
  return copy
}

function monthStart(day: Date, amount = 0) {
  const copy = new Date(day)
  copy.setUTCDate(1)
  copy.setUTCMonth(copy.getUTCMonth() + amount)
  return copy
}

function activeEvents(events: Capture[], iso: string) {
  return events.filter(({ draft }) => draft.starts_on && draft.ends_on &&
    draft.starts_on <= iso && iso <= draft.ends_on)
}

export function Calendar({ captures, onOpen }: { captures: Capture[]; onOpen: (id: string) => void }) {
  const approved = captures.filter(capture => capture.reviewed_at && capture.draft.starts_on)
  const initialDay = approved[0]?.draft.starts_on ?? toIso(new Date())
  const [focusedDate, setFocusedDate] = useState(initialDay)
  const [visibleMonth, setVisibleMonth] = useState(() => monthStart(fromIso(initialDay)))
  const firstDay = translatedDay(visibleMonth, -((visibleMonth.getUTCDay() + 6) % 7))
  const days = Array.from({ length: 42 }, (_, index) => translatedDay(firstDay, index))
  const selectedEvents = activeEvents(approved, focusedDate)

  function moveMonth(amount: number) {
    const month = monthStart(visibleMonth, amount)
    setVisibleMonth(month)
    setFocusedDate(toIso(month))
  }

  return (
    <section className="calendar panel" aria-label="Event calendar">
      <div className="panel-heading calendar-heading">
        <div>
          <h2>{monthFormatter.format(visibleMonth)}</h2>
          <p>{approved.length} approved {approved.length === 1 ? 'event' : 'events'}</p>
        </div>
        <div className="button-row">
          <button className="icon-button" type="button" aria-label="Previous month" onClick={() => moveMonth(-1)}><ChevronLeft size={18} /></button>
          <button className="icon-button" type="button" aria-label="Next month" onClick={() => moveMonth(1)}><ChevronRight size={18} /></button>
        </div>
      </div>
      <div className="calendar-grid">
        {weekdays.map(day => <div className="weekday" key={day}>{day}</div>)}
        {days.map(day => {
          const iso = toIso(day)
          const events = activeEvents(approved, iso)
          return (
            <button
              type="button"
              className="day"
              key={iso}
              data-outside={day.getUTCMonth() !== visibleMonth.getUTCMonth()}
              aria-label={`${dayFormatter.format(day)}, ${events.length} events`}
              aria-pressed={iso === focusedDate}
              onClick={() => setFocusedDate(iso)}
            >
              <span className="day-number">{day.getUTCDate()}</span>
              {events.slice(0, 2).map(event => <span className="calendar-event" key={event.id}>{captureName(event)}</span>)}
              {events.length > 2 && <span className="calendar-more">+{events.length - 2} more</span>}
            </button>
          )
        })}
      </div>
      <div className="daily-events">
        <h3><CalendarDays size={16} /> {dayFormatter.format(fromIso(focusedDate))}</h3>
        {selectedEvents.length === 0 && <p>No approved events scheduled.</p>}
        {selectedEvents.map(event => (
          <button className="daily-event" type="button" key={event.id} onClick={() => onOpen(event.id)}>
            <span><strong>{captureName(event)}</strong><small>{event.draft.game}</small></span>
            <span>{event.draft.event_type && eventLabels[event.draft.event_type]}</span>
          </button>
        ))}
      </div>
    </section>
  )
}
