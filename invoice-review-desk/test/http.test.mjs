import assert from 'node:assert/strict';
import { once } from 'node:events';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { createApp } from '../server.mjs';
import { invoiceIssue, parseMoney } from '../src/invoices.mjs';

async function openApp(t, options) {
  const server = createApp(options).listen(0, '127.0.0.1');
  let closing;
  const close = () => closing ??= new Promise((resolve, reject) => {
    server.close(error => error ? reject(error) : resolve());
  });
  t.after(close);
  await once(server, 'listening');
  const address = `http://127.0.0.1:${server.address().port}`;

  return {
    post: body => fetch(`${address}/api/extract`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
    }),
    approve: (invoiceId, draft, mediaType = 'application/json') =>
      fetch(`${address}/api/invoices/${invoiceId}/approval`, {
        method: 'PUT',
        headers: { 'Content-Type': mediaType },
        body: JSON.stringify(draft),
      }),
    open: path => fetch(address + path),
    close,
  };
}

test('the server exposes the app and an extract endpoint', async t => {
  const { open } = await openApp(t);
  const page = await open('/');
  assert.equal(page.status, 200);
  assert.match(await page.text(), /Invoice Review Desk/);

  const invalidMethod = await open('/api/extract');
  assert.equal(invalidMethod.status, 405);
  assert.equal(invalidMethod.headers.get('allow'), 'POST');
  await invalidMethod.text();
});

test('the API returns a balanced draft and flags an unbalanced draft', async t => {
  const { post } = await openApp(t);
  const [normal, mismatch] = await Promise.all([
    post(JSON.stringify({ invoiceId: 'harbor' })),
    post(JSON.stringify({ invoiceId: 'northline' })),
  ]);

  assert.equal(normal.status, 200);
  const ready = await normal.json();
  assert.equal(ready.status, 'ready');
  assert.equal(ready.draft.total, 138_240);
  assert.equal(invoiceIssue(ready.draft), null);

  assert.equal(mismatch.status, 200);
  const review = await mismatch.json();
  assert.equal(review.status, 'manual_review');
  assert.equal(review.reason, 'totals_mismatch');
  assert.equal(review.draft.total, 249_200);
  assert.match(invoiceIssue(review.draft), /must equal/);
});

test('invalid requests return 400 without running extraction', async t => {
  const { post } = await openApp(t, {
    extractor: () => assert.fail('Unexpected extraction'),
  });
  for (const body of ['{', '{}', '{"invoiceId": 3}', '{"invoiceId": "unknown"}', ' '.repeat(4_097)]) {
    const response = await post(body);
    assert.equal(response.status, 400);
    assert.deepEqual(await response.json(), { status: 'invalid_input' });
  }
});

test('a timeout aborts the extractor and returns an empty draft', async t => {
  let aborted = false;
  const { post } = await openApp(t, {
    timeoutMs: 30,
    extractor: (_invoice, signal) => new Promise((_, reject) => {
      signal.addEventListener('abort', () => {
        aborted = true;
        reject(signal.reason);
      }, { once: true });
    }),
  });

  const response = await post(JSON.stringify({ invoiceId: 'fieldwork' }));
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { status: 'manual_review', reason: 'timeout', draft: null });
  assert.equal(aborted, true);
});

test('invalid extractor output and exceptions use the manual path', async t => {
  const { post } = await openApp(t, {
    extractor(invoice) {
      if (invoice.id === 'northline') throw new Error('Simulated extraction failure');
      return { vendor: 'Missing values' };
    },
  });

  const malformed = await post(JSON.stringify({ invoiceId: 'harbor' }));
  assert.deepEqual(await malformed.json(), { status: 'manual_review', reason: 'invalid_output', draft: null });
  const failed = await post(JSON.stringify({ invoiceId: 'northline' }));
  assert.deepEqual(await failed.json(), { status: 'manual_review', reason: 'extractor_error', draft: null });
});

test('money parsing uses integer cents and rejects extra precision', () => {
  assert.equal(parseMoney(' 20.5 '), 2_050);
  assert.equal(parseMoney('0'), 0);
  assert.equal(parseMoney('14.001'), null);
  assert.equal(parseMoney('1e3'), null);
  assert.equal(parseMoney('-10'), null);
  assert.equal(parseMoney(''), null);
});

const harborDraft = {
  vendor: 'Harbor Supply Co.',
  number: 'HS-1042',
  subtotal: 128_000,
  tax: 10_240,
  total: 138_240,
};

test('approval validates money and invoice identity before saving', async t => {
  const { approve, open } = await openApp(t);

  const mismatch = await approve('harbor', { ...harborDraft, total: 1 });
  assert.equal(mismatch.status, 400);
  assert.deepEqual(await mismatch.json(), {
    status: 'invalid_input',
    message: 'Subtotal plus tax must equal the total.',
  });

  const decimal = await approve('harbor', { ...harborDraft, subtotal: 128_000.5 });
  assert.equal(decimal.status, 400);
  await decimal.text();

  const missing = await approve('unknown', harborDraft);
  assert.equal(missing.status, 404);
  await missing.text();

  const unsupported = await approve('harbor', harborDraft, 'text/plain');
  assert.equal(unsupported.status, 415);
  await unsupported.text();

  const list = await open('/api/approvals');
  assert.deepEqual(await list.json(), { approvals: [] });
});

test('concurrent approvals retain the first write and exact retries return it', async t => {
  const { approve, open } = await openApp(t);
  const drafts = [harborDraft, { ...harborDraft, vendor: 'Harbor Supply Company' }];
  const responses = await Promise.all(drafts.map(draft => approve('harbor', draft)));
  assert.deepEqual(responses.map(response => response.status).sort(), [201, 409]);

  const winner = responses.findIndex(response => response.status === 201);
  const { approval } = await responses[winner].json();
  assert.equal(approval.vendor, drafts[winner].vendor);
  assert.equal(approval.invoiceId, 'harbor');
  assert.ok(Number.isFinite(Date.parse(approval.approvedAt)));
  assert.deepEqual(await responses[1 - winner].json(), { status: 'already_approved', approval });

  const replay = await approve('harbor', { ...drafts[winner], vendor: ` ${approval.vendor} ` });
  assert.equal(replay.status, 200);
  assert.deepEqual(await replay.json(), { status: 'approved', approval });
  const list = await open('/api/approvals');
  assert.deepEqual(await list.json(), { approvals: [approval] });
});

test('approvals survive a server restart and remain idempotent', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'invoice-review-'));
  const databasePath = join(directory, 'test.sqlite');
  let first;
  let restarted;
  t.after(async () => {
    await first?.close();
    await restarted?.close();
    await rm(directory, { recursive: true, force: true });
  });

  first = await openApp(t, { databasePath });
  const saved = await first.approve('harbor', harborDraft);
  assert.equal(saved.status, 201);
  const { approval } = await saved.json();
  await first.close();

  restarted = await openApp(t, { databasePath });
  const list = await restarted.open('/api/approvals');
  assert.deepEqual(await list.json(), { approvals: [approval] });
  const replay = await restarted.approve('harbor', harborDraft);
  assert.equal(replay.status, 200);
  assert.deepEqual(await replay.json(), { status: 'approved', approval });
});
