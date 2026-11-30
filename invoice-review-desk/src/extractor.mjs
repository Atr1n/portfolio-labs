import { setTimeout as delay } from 'node:timers/promises';
import { invoiceIssue, isInvoiceDraft, parseMoney } from './invoices.mjs';

export async function demoExtractor(invoice, signal) {
  await delay(invoice.mode === 'timeout' ? 2_000 : 180, undefined, { signal });
  const [numberLine, vendorLine, ...amountLines] = invoice.source.split('\n');
  const [subtotal, tax, total] = amountLines.map(line => parseMoney(line.split('USD ')[1]));

  return {
    number: numberLine.slice('Invoice # '.length),
    vendor: vendorLine.slice('Vendor: '.length),
    subtotal,
    tax,
    total: invoice.mode === 'mismatch' ? total - 10_000 : total,
  };
}

export async function extractInvoice(invoice, extractor, timeoutMs) {
  const controller = new AbortController();
  const failure = reason => ({ status: 'manual_review', reason, draft: null });
  let timer;

  const timeout = new Promise(resolve => {
    timer = setTimeout(() => {
      resolve(failure('timeout'));
      controller.abort();
    }, timeoutMs);
  });

  const extraction = Promise.resolve()
    .then(() => extractor(invoice, controller.signal))
    .then(draft => {
      if (!isInvoiceDraft(draft)) return failure('invalid_output');

      const { number, vendor, subtotal, tax, total } = draft;
      const result = { number: number.trim(), vendor: vendor.trim(), subtotal, tax, total };
      return invoiceIssue(result)
        ? { status: 'manual_review', reason: 'totals_mismatch', draft: result }
        : { status: 'ready', draft: result };
    })
    .catch(() => failure('extractor_error'));

  try {
    return await Promise.race([extraction, timeout]);
  } finally {
    clearTimeout(timer);
  }
}
