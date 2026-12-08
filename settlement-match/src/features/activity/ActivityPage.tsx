import { Activity as ActivityIcon, Check, RefreshCw } from 'lucide-react';
import type { Activity } from '../../../domain/types.ts';
import { dateTime } from '../../shared/lib/format.ts';

export function ActivityPage({ events }: { events: Activity[] }) {
  return (
    <section className="activity" aria-labelledby="activity-list">
      <header className="activity__heading"><ActivityIcon size={21} aria-hidden /><h2 id="activity-list">Recent events</h2></header>
      <ol className="activity__list">{events.map((event) => (
        <li className="activity__event" key={event.id}>
          <span className={`activity__icon activity__icon--${event.type}`}>{event.type === 'scan' ? <RefreshCw size={18} /> : <Check size={19} />}</span>
          <div><strong>{event.type === 'scan' ? 'Reconciliation run completed' : `Confirmed ${event.transferId}`}</strong>
            <p>{event.type === 'scan' ? 'Candidate payouts were recalculated.' : `Linked to ${event.payoutId}.`}</p></div>
          <time dateTime={event.at}>{dateTime(event.at)}</time>
        </li>
      ))}</ol>
    </section>
  );
}
