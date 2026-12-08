import { probability } from './model.ts';
import weights from './weights.json' with { type: 'json' };
import type { Candidate, ConfirmInput, Order, Payout, Record, Snapshot, Sources, Transfer, Workspace } from './types.ts';

const day = 86_400_000;
const canonical = (value: string) => value.toUpperCase().replace(/[^A-Z0-9]/g, '');

export class MatchError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function candidate(transfer: Transfer, payout: Payout, orders: Map<string, Order>, available: boolean): Candidate {
  let gross = 0;
  let fees = 0;
  let refunds = 0;
  const verified = new Set<string>();
  for (const entry of payout.entries) {
    gross += entry.gross;
    fees += entry.fee;
    refunds += entry.refund;
    const order = orders.get(entry.orderId);
    if (order?.amount === entry.gross && order.refunded === entry.refund) verified.add(entry.orderId);
  }
  const net = gross - fees - refunds;
  const difference = transfer.amount - net;
  const exactReference = Boolean(canonical(transfer.bankReference)) && canonical(transfer.bankReference) === canonical(payout.reference);
  const dateGap = Math.abs(Date.parse(transfer.receivedAt) - Date.parse(payout.paidAt)) / day;
  const orderCount = payout.entries.length;
  const score = Math.min(0.99, probability([
    Math.exp(-Math.abs(difference) / Math.max(15000, transfer.amount * 0.02)),
    Number(exactReference), Math.max(0, 1 - dateGap / 7), orderCount ? verified.size / orderCount : 0,
  ], weights));
  return {
    payoutId: payout.id, reference: payout.reference, paidAt: payout.paidAt, score,
    gross, fees, refunds, net, difference, matchedOrders: verified.size, orderCount, exactReference, available,
    eligible: available && difference === 0 && orderCount > 0 && verified.size === orderCount,
  };
}

export function reconcile(sources: Sources, workspace: Workspace): Snapshot {
  const used = new Map(workspace.decisions.map((item) => [item.payoutId, item.transferId]));
  const decisions = new Map(workspace.decisions.map((item) => [item.transferId, item.payoutId]));
  const orders = new Map(sources.orders.map((order) => [order.id, order]));
  const records: Record[] = sources.transfers.map((transfer) => {
    const confirmedPayoutId = decisions.get(transfer.id);
    const candidates = sources.payouts
      .filter((payout) => payout.channel === transfer.channel && payout.currency === transfer.currency
        && Math.abs(Date.parse(transfer.receivedAt) - Date.parse(payout.paidAt)) <= 7 * day)
      .map((payout) => candidate(transfer, payout, orders, !used.has(payout.id) || used.get(payout.id) === transfer.id))
      .filter((item) => item.payoutId === confirmedPayoutId || (item.available && (item.score >= .33 || item.eligible)))
      .sort((a, b) => Number(b.payoutId === confirmedPayoutId) - Number(a.payoutId === confirmedPayoutId)
        || b.score - a.score || a.payoutId.localeCompare(b.payoutId))
      .slice(0, 4);
    const best = candidates[0];
    const ready = best?.eligible && best.exactReference
      && !candidates.some((item) => item !== best && item.eligible);
    return {
      transfer, confirmedPayoutId, candidates,
      status: confirmedPayoutId ? 'confirmed' : ready ? 'ready' : best ? 'review' : 'unmatched',
    };
  });
  return {
    revision: workspace.revision, records, events: workspace.events,
    sources: { bank: sources.transfers.length, marketplace: sources.payouts.length, orders: sources.orders.length },
  };
}

export function confirmMatch(sources: Sources, workspace: Workspace, input: ConfirmInput, at: string): Workspace {
  const existing = workspace.decisions.find((item) => item.transferId === input.transferId);
  if (existing?.payoutId === input.payoutId) return workspace;
  if (input.revision !== workspace.revision || existing) throw new MatchError(409, 'The queue changed. Review the latest data.');
  const record = reconcile(sources, workspace).records.find((item) => item.transfer.id === input.transferId);
  if (!record) throw new MatchError(404, 'Transfer not found.');
  if (!record.candidates.find((item) => item.payoutId === input.payoutId)?.eligible) {
    throw new MatchError(422, 'The payout cannot be confirmed until balances and order records agree.');
  }
  const { transferId, payoutId } = input;
  return {
    revision: workspace.revision + 1,
    decisions: [...workspace.decisions, { transferId, payoutId }],
    events: [{ id: `confirm-${workspace.revision + 1}`, type: 'confirmation', at, transferId, payoutId }, ...workspace.events],
  };
}

export function recordScan(workspace: Workspace, at: string): Workspace {
  return {
    ...workspace,
    revision: workspace.revision + 1,
    events: [{ id: `scan-${workspace.revision + 1}`, type: 'scan', at }, ...workspace.events],
  };
}

export function explainMatch(candidate: Candidate): string {
  if (candidate.eligible && !candidate.exactReference) {
    return 'The net amount and order ledger agree. The bank and marketplace references differ, so review the source references before confirming.';
  }
  if (candidate.eligible) return 'The reference, bank deposit, and order ledger support this match.';
  if (candidate.difference !== 0) return 'The net marketplace payout differs from the bank deposit. Check the fee and refund lines before confirming.';
  return 'Some statement entries do not agree with the order ledger. Verify the source orders before confirming.';
}
