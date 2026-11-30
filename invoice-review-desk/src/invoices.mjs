export const invoices = [
  {
    id: 'harbor',
    vendor: 'Harbor Supply Co.',
    number: 'HS-1042',
    mode: 'normal',
    source: [
      'Invoice # HS-1042',
      'Vendor: Harbor Supply Co.',
      'Subtotal: USD 1280.00',
      'Tax: USD 102.40',
      'Total: USD 1382.40',
    ].join('\n'),
  },
  {
    id: 'northline',
    vendor: 'Northline Freight',
    number: 'NF-2081',
    mode: 'mismatch',
    source: [
      'Invoice # NF-2081',
      'Vendor: Northline Freight',
      'Subtotal: USD 2400.00',
      'Tax: USD 192.00',
      'Total: USD 2592.00',
    ].join('\n'),
  },
  {
    id: 'fieldwork',
    vendor: 'Fieldwork Studio',
    number: 'FS-0036',
    mode: 'timeout',
    source: [
      'Invoice # FS-0036',
      'Vendor: Fieldwork Studio',
      'Subtotal: USD 645.00',
      'Tax: USD 0.00',
      'Total: USD 645.00',
    ].join('\n'),
  },
];

const maxAmountCents = 999_999_999;

export function parseMoney(value) {
  const match = /^(\d{1,7})(?:\.(\d{1,2}))?$/.exec(value.trim());
  if (!match) return null;
  const [, dollars, fraction = ''] = match;
  return Number(dollars) * 100 + Number(fraction.padEnd(2, '0'));
}

export function isInvoiceDraft(draft) {
  const validText = value =>
    typeof value === 'string' && value.trim().length > 0 && value.length <= 100;

  return Boolean(
    draft &&
    validText(draft.number) &&
    validText(draft.vendor) &&
    ['subtotal', 'tax', 'total'].every(key => {
      const amount = draft[key];
      return Number.isSafeInteger(amount) && amount >= 0 && amount <= maxAmountCents;
    }),
  );
}

export function invoiceIssue(draft) {
  if (!isInvoiceDraft(draft)) return 'Enter a vendor, invoice number and three valid USD amounts.';
  if (draft.subtotal + draft.tax !== draft.total) return 'Subtotal plus tax must equal the total.';
  return null;
}
