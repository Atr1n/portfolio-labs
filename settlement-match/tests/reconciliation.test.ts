import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { initialWorkspace, makeSources } from '../domain/fixtures.ts';
import { confirmMatch, MatchError, reconcile, recordScan } from '../domain/reconciliation.ts';
import { Ledger } from '../server/ledger.ts';

const timestamp = '2026-11-30T15:00:00Z';

test('ranks the 15-order payout first and reconciles gross, fees and refunds in integer cents', () => {
  const snapshot = reconcile(makeSources(), initialWorkspace());
  const first = snapshot.records[0]!;
  assert.equal(first.status, 'review');
  assert.deepEqual(first.candidates.map((candidate) => candidate.payoutId), ['PAY-1048', 'PAY-1031']);
  const top = first.candidates[0]!;
  assert.deepEqual(
    [top.gross, top.fees, top.refunds, top.net, top.difference, top.matchedOrders, top.eligible],
    [1428000, 71600, 44000, 1312400, 0, 15, true],
  );
  assert.equal(top.exactReference, false);
});

test('blocks a candidate with a variance even when the source reference matches exactly', () => {
  const sources = makeSources();
  const workspace = initialWorkspace();
  const record = reconcile(sources, workspace).records.find((item) => item.transfer.id === 'TRF-1045')!;
  assert.equal(record.candidates[0]?.exactReference, true);
  assert.throws(() => confirmMatch(sources, workspace, {
    transferId: 'TRF-1045', payoutId: 'PAY-1045', revision: 0,
  }, timestamp), (error) => error instanceof MatchError && error.status === 422);
});

test('duplicate payout lines cannot pass the order ledger check', () => {
  const sources = makeSources();
  const payout = sources.payouts.find((item) => item.id === 'PAY-1048')!;
  const duplicate = payout.entries[0]!;
  payout.entries.push(duplicate);
  sources.transfers[0]!.amount += duplicate.gross - duplicate.fee - duplicate.refund;
  sources.transfers[0]!.bankReference = payout.reference;
  const record = reconcile(sources, initialWorkspace()).records[0]!;
  assert.equal(record.candidates.find((item) => item.payoutId === 'PAY-1048')?.eligible, false);
});

test('rejects stale revisions and preserves the original confirmation on client retry', () => {
  const sources = makeSources();
  const workspace = initialWorkspace();
  const input = { transferId: 'TRF-1048', payoutId: 'PAY-1048', revision: 0 };
  assert.throws(() => confirmMatch(sources, recordScan(workspace, timestamp), input, timestamp),
    (error) => error instanceof MatchError && error.status === 409);
  const saved = confirmMatch(sources, workspace, input, timestamp);
  assert.equal(confirmMatch(sources, saved, input, timestamp), saved);
  assert.equal(saved.events.filter((event) => event.transferId === 'TRF-1048').length, 1);
});

test('reserves a confirmed payout against use by a second transfer', () => {
  const sources = makeSources();
  sources.transfers.push({ ...sources.transfers[0]!, id: 'TRF-1234' });
  const workspace = confirmMatch(sources, initialWorkspace(), {
    transferId: 'TRF-1048', payoutId: 'PAY-1048', revision: 0,
  }, timestamp);
  assert.equal(reconcile(sources, workspace).records.find((item) => item.transfer.id === 'TRF-1234')
    ?.candidates.some((item) => item.payoutId === 'PAY-1048'), false);
});

test('persists decisions across API restarts', () => {
  const directory = mkdtempSync(join(tmpdir(), 'settlement-'));
  const path = join(directory, 'ledger.sqlite');
  try {
    const first = new Ledger(path);
    try {
      first.confirm({ transferId: 'TRF-1048', payoutId: 'PAY-1048', revision: 0 });
    } finally {
      first.close();
    }
    const second = new Ledger(path);
    try {
      assert.equal(second.snapshot().records[0]?.status, 'confirmed');
      assert.equal(second.snapshot().revision, 1);
    } finally {
      second.close();
    }
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
});
