import { explainMatch } from '../domain/reconciliation.ts';
import type { Candidate } from '../domain/types.ts';

export async function explain(candidate: Candidate) {
  const key = process.env.OPENAI_API_KEY;
  const model = process.env.OPENAI_MODEL;
  if (!key || !model) return { origin: 'rules', text: explainMatch(candidate) };
  const endpoint = new URL('chat/completions', process.env.OPENAI_BASE_URL ?? 'https://api.openai.com/v1/');
  const response = await fetch(endpoint, {
    method: 'POST',
    signal: AbortSignal.timeout(8000),
    headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      model,
      messages: [
        { role: 'system', content: 'Explain the supplied synthetic payout evidence in two concise sentences. Use the supplied facts and preserve the difference between reference agreement and a confirmed decision. Do not recommend overriding a failed balance check. Currency values are in USD cents.' },
        { role: 'user', content: JSON.stringify({
          exactReference: candidate.exactReference, grossCents: candidate.gross, feeCents: candidate.fees,
          refundCents: candidate.refunds, differenceCents: candidate.difference,
          matchedOrders: candidate.matchedOrders, orderCount: candidate.orderCount,
        }) },
      ],
      max_completion_tokens: 220,
    }),
  });
  if (!response.ok) throw new Error('The explanation service is unavailable.');
  const data = await response.json();
  const text: unknown = data.choices?.[0]?.message?.content;
  if (typeof text !== 'string' || !text.trim() || text.length > 1200) throw new Error('The explanation service returned an invalid answer.');
  return { origin: 'llm', text: text.trim() };
}
