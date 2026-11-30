import assert from 'node:assert/strict';
import { once } from 'node:events';
import test from 'node:test';
import { createApp } from '../server.mjs';
import { invoiceIssue, parseMoney } from '../src/invoices.mjs';

async function openApp(t, options) {
  const server = createApp(options).listen(0, '127.0.0.1');
  t.after(() => new Promise((resolve, reject) => {
    server.close(error => error ? reject(error) : resolve());
  }));
  await once(server, 'listening');
  const address = `http://127.0.0.1:${server.address().port}`;

  return {
    post: body => fetch(`${address}/api/extract`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
    }),
    open: path => fetch(address + path),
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
