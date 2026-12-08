import { Banknote, CircleCheck, Receipt, ShoppingBag } from 'lucide-react';
import type { Snapshot } from '../../../domain/types.ts';

export function SourcesPage({ sources }: Pick<Snapshot, 'sources'>) {
  const items = [
    { title: 'Bank transfers', description: 'Bank reference, channel, date, currency and deposited amount.', total: sources.bank, Icon: Banknote },
    { title: 'Marketplace statements', description: 'Payout references and settlement lines for sales, fees and refunds.', total: sources.marketplace, Icon: ShoppingBag },
    { title: 'Order ledger', description: 'Source order totals and refunded amounts used to verify payout lines.', total: sources.orders, Icon: Receipt },
  ];
  return (
    <section className="sources" aria-label="Data sources">
      {items.map(({ title, description, total, Icon }) => (
        <article className="sources__card" key={title}>
          <span className="sources__icon"><Icon size={24} aria-hidden /></span>
          <h2>{title}</h2><p>{description}</p>
          <div className="sources__total"><CircleCheck size={16} aria-hidden /> {total} records loaded</div>
        </article>
      ))}
    </section>
  );
}
