import express from 'express';
import type { ErrorRequestHandler } from 'express';
import { resolve } from 'node:path';
import { z } from 'zod';
import { MatchError } from '../domain/reconciliation.ts';
import { Ledger } from './ledger.ts';
import { explain } from './explanation.ts';

const ledger = new Ledger(process.env.SETTLEMENT_DB ?? '.data/settlement.sqlite');
const app = express();
app.disable('x-powered-by');
app.use('/api', (_request, response, next) => {
  response.set('Cache-Control', 'no-store');
  next();
});
app.use('/api', express.json({ limit: '12kb' }));

const transferId = z.string().regex(/^TRF-\d{4}$/);
const payoutId = z.string().regex(/^PAY-\d{4}$/);
const confirmation = z.strictObject({ transferId, payoutId, revision: z.int().nonnegative() });

app.get('/api/workspace', (_request, response) => { response.json(ledger.snapshot()); });
app.post('/api/scans', (_request, response) => { response.json(ledger.scan()); });
app.post('/api/confirmations', (request, response) => {
  response.json(ledger.confirm(confirmation.parse(request.body)));
});
app.get('/api/transfers/:id/payouts/:payout/explanation', async (request, response) => {
  const id = transferId.parse(request.params.id);
  const payout = payoutId.parse(request.params.payout);
  const candidate = ledger.snapshot().records.find((record) => record.transfer.id === id)
    ?.candidates.find((item) => item.payoutId === payout);
  if (!candidate) throw new MatchError(404, 'Candidate not found.');
  try {
    response.json(await explain(candidate));
  } catch {
    throw new MatchError(503, 'The explanation service is unavailable. The source evidence is still available.');
  }
});
app.use('/api', (_request, response) => { response.status(404).json({ error: 'Endpoint not found.' }); });
app.use(express.static(resolve('dist')));

const errors: ErrorRequestHandler = (error, _request, response, _next) => {
  if (error instanceof MatchError) {
    response.status(error.status).json({ error: error.message });
  } else if (error instanceof z.ZodError || error instanceof SyntaxError) {
    response.status(400).json({ error: 'The request is invalid.' });
  } else if (error?.status === 413) {
    response.status(413).json({ error: 'Request exceeds the allowed size.' });
  } else {
    console.error(error);
    response.status(500).json({ error: 'The workspace is unavailable.' });
  }
};
app.use(errors);
const port = Number(process.env.PORT ?? 4174);
app.listen(port, '127.0.0.1', () => {
  console.log(`Settlement Match listening at http://127.0.0.1:${port}`);
});
