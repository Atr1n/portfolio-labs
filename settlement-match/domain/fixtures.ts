import type { Channel, Order, Payout, Sources, Transfer, Workspace } from './types.ts';

export const asOf = '2026-11-30';
const channels: Channel[] = ['Northstar', 'MarketLane', 'Shopline'];
const amounts = [13124, 7245.5, 21980, 3980.2, 9850, 6112.75, 17490, 8320, 4420, 12000, 9120, 3780];
const priorConfirmations = [1, 2, 4, 6, 7, 8, 9];

export function makeSources(): Sources {
  const orders: Order[] = [];
  const payouts: Payout[] = [];
  const transfers: Transfer[] = [];
  amounts.forEach((dollars, index) => {
    const amount = Math.round(dollars * 100);
    const channel = channels[index % channels.length]!;
    const date = `2026-11-${String(30 - Math.floor(index / 2)).padStart(2, '0')}`;
    const serial = 1048 - index;
    const reference = `SET-${serial}`;
    const count = index === 0 ? 15 : 5 + (index % 6);
    const fees = index === 0 ? 71600 : 4200 + index * 210;
    const refunds = index === 0 ? 44000 : index % 3 === 0 ? 14200 : 0;
    const net = index === 3 ? amount + 4500 : amount;
    const gross = net + fees + refunds;
    const entries = Array.from({ length: count }, (_, n) => ({
      orderId: `ORD-${serial}-${String(n + 1).padStart(2, '0')}`,
      gross: Math.floor(gross / count) + (n === 0 ? gross % count : 0),
      fee: Math.floor(fees / count) + (n === 0 ? fees % count : 0),
      refund: n < 2 ? Math.floor(refunds / 2) + (n === 0 ? refunds % 2 : 0) : 0,
    }));
    transfers.push({
      id: `TRF-${serial}`, channel, receivedAt: date, amount, currency: 'USD',
      bankReference: index === 0 ? 'NST MERCHANT NOV' : reference,
    });
    if (index === 11) return;
    orders.push(...entries.map((entry) => ({
      id: entry.orderId, amount: entry.gross, refunded: entry.refund,
    })));
    payouts.push({ id: `PAY-${serial}`, channel, reference, paidAt: date, currency: 'USD', entries });
    if (index === 0) {
      const alternative = [{ orderId: 'ORD-ALT-01', gross: amount + 8600, fee: 3200, refund: 0 }];
      orders.push({ id: 'ORD-ALT-01', amount: alternative[0]!.gross, refunded: 0 });
      payouts.push({
        id: 'PAY-1031', channel, reference: 'SET-1031', paidAt: '2026-11-28',
        currency: 'USD', entries: alternative,
      });
    }
  });
  return { orders, payouts, transfers };
}

export function initialWorkspace(): Workspace {
  const decisions = priorConfirmations.map((index) => ({
    transferId: `TRF-${1048 - index}`, payoutId: `PAY-${1048 - index}`,
  }));
  return {
    revision: 0,
    decisions,
    events: decisions.slice().reverse().map((decision, index) => ({
      id: `seed-${index}`, type: 'confirmation', at: `2026-11-29T${String(15 - index).padStart(2, '0')}:20:00.000Z`,
      ...decision,
    })),
  };
}
