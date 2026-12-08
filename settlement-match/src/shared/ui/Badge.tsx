import type { Status } from '../../../domain/types.ts';

export const statusLabels: Record<Status, string> = {
  confirmed: 'Confirmed', ready: 'Ready', review: 'Needs review', unmatched: 'Unmatched',
};

export function Badge({ status }: { status: Status }) {
  return <span className={`badge badge--${status}`}><span className="badge__dot" />{statusLabels[status]}</span>;
}
