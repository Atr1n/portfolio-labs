import { Banknote, CircleCheck, Clock3, ScanLine } from 'lucide-react';
import type { Snapshot } from '../../../domain/types.ts';
import { money, percent } from '../../shared/lib/format.ts';

export function Metrics({ records }: Pick<Snapshot, 'records'>) {
  const confirmed = records.filter((record) => record.status === 'confirmed');
  const amount = records.reduce((sum, record) => sum + record.transfer.amount, 0);
  const confirmedAmount = confirmed.reduce((sum, record) => sum + record.transfer.amount, 0);
  const attention = records.filter((record) => ['review', 'unmatched'].includes(record.status)).length;
  const coverage = records.length ? confirmed.length / records.length : 0;
  const metrics = [
    { label: 'Bank deposits', value: money(amount), meta: `${records.length} transfers received`, Icon: Banknote, variant: 'primary' },
    { label: 'Confirmed value', value: money(confirmedAmount), meta: `${confirmed.length} confirmed transfers`, Icon: CircleCheck, variant: 'green' },
    { label: 'Needs attention', value: String(attention), meta: 'Review or missing evidence', Icon: Clock3, variant: 'amber' },
    { label: 'Match coverage', value: percent(coverage), meta: 'Share of transfers confirmed', Icon: ScanLine, variant: 'neutral' },
  ];

  return <section className="metrics" aria-label="Reconciliation metrics">
    {metrics.map(({ label, value, meta, Icon, variant }) => (
      <article className={`metric metric--${variant}`} key={label}>
        <div className="metric__top"><span>{label}</span><span className="metric__icon"><Icon size={17} aria-hidden /></span></div>
        <strong className="metric__amount">{value}</strong>
        <span className="metric__meta">{meta}</span>
      </article>
    ))}
  </section>;
}
