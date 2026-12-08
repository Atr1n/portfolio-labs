export type Channel = 'Northstar' | 'MarketLane' | 'Shopline';
export type Status = 'confirmed' | 'ready' | 'review' | 'unmatched';

export interface Transfer {
  id: string;
  channel: Channel;
  bankReference: string;
  receivedAt: string;
  amount: number;
  currency: 'USD';
}

export interface Order {
  id: string;
  amount: number;
  refunded: number;
}

export interface Payout {
  id: string;
  channel: Channel;
  reference: string;
  paidAt: string;
  currency: 'USD';
  entries: Array<{ orderId: string; gross: number; fee: number; refund: number }>;
}

export interface Sources {
  transfers: Transfer[];
  payouts: Payout[];
  orders: Order[];
}

export interface Candidate {
  payoutId: string;
  reference: string;
  paidAt: string;
  score: number;
  gross: number;
  fees: number;
  refunds: number;
  net: number;
  difference: number;
  matchedOrders: number;
  orderCount: number;
  exactReference: boolean;
  available: boolean;
  eligible: boolean;
}

export interface Record {
  transfer: Transfer;
  status: Status;
  candidates: Candidate[];
  confirmedPayoutId?: string;
}

export interface Activity {
  id: string;
  type: 'confirmation' | 'scan';
  at: string;
  transferId?: string;
  payoutId?: string;
}

export interface Decision {
  transferId: string;
  payoutId: string;
}

export interface Workspace {
  revision: number;
  decisions: Decision[];
  events: Activity[];
}

export interface Snapshot {
  revision: number;
  records: Record[];
  events: Activity[];
  sources: { bank: number; marketplace: number; orders: number };
}

export interface ConfirmInput extends Decision {
  revision: number;
}
