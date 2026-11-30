import { invoiceIssue, invoices, parseMoney } from '/src/invoices.mjs';

const queue = document.querySelector('#queue');
const form = document.querySelector('#review-form');
const extractButton = document.querySelector('#extract');
const manualButton = document.querySelector('#manual');
const approveButton = document.querySelector('#approve');
const notice = document.querySelector('#notice');
const validation = document.querySelector('#validation');
const fields = ['vendor', 'number', 'subtotal', 'tax', 'total'];
const records = new Map();

let selectedId = invoices[0].id;
let activeRequest;

const messages = {
  empty: 'Extract the fields or enter them from the source invoice.',
  loading: 'Extracting invoice fields…',
  ready: 'Compare the extracted fields with the source invoice.',
  manual: 'Enter and verify the fields against the source invoice.',
  totals_mismatch: 'The extracted amounts do not balance. Check the total against the source invoice.',
  timeout: 'Extraction timed out. You can enter the fields manually or try again.',
  invalid_output: 'Extraction returned incomplete fields. You can enter them manually.',
  extractor_error: 'Extraction could not finish. You can enter the fields manually or try again.',
  approved: 'Invoice approved for this session.',
};

const labels = {
  empty: 'Awaiting review',
  loading: 'Extracting',
  ready: 'Review required',
  manual: 'Manual review',
  totals_mismatch: 'Totals mismatch',
  timeout: 'Extraction timed out',
  invalid_output: 'Manual review',
  extractor_error: 'Manual review',
  approved: 'Approved',
};

const field = name => form.elements.namedItem(name);
const currentRecord = () => records.get(selectedId) ?? { status: 'empty' };

function formatDraft(draft) {
  return Object.fromEntries(fields.map(name => {
    const value = draft?.[name];
    const formatted = typeof value === 'number' ? (value / 100).toFixed(2) : value ?? '';
    return [name, formatted];
  }));
}

function readFields() {
  return Object.fromEntries(fields.map(name => [name, field(name).value]));
}

function toDraft(values) {
  return {
    vendor: values.vendor.trim(),
    number: values.number.trim(),
    subtotal: parseMoney(values.subtotal),
    tax: parseMoney(values.tax),
    total: parseMoney(values.total),
  };
}

function updateValidation(record) {
  const issue = invoiceIssue(toDraft(readFields()));
  validation.textContent = record.showValidation ? issue ?? '' : '';
  approveButton.disabled = Boolean(issue) || record.status === 'approved';
}

function renderQueue() {
  const approved = [...records.values()].filter(record => record.status === 'approved').length;
  document.querySelector('#queue-count').textContent = `${approved} of ${invoices.length} approved`;

  queue.replaceChildren(...invoices.map(invoice => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'queue-item';
    if (selectedId === invoice.id) button.setAttribute('aria-current', 'true');

    const vendor = document.createElement('strong');
    vendor.textContent = invoice.vendor;
    const label = document.createElement('span');
    label.textContent = labels[records.get(invoice.id)?.status ?? 'empty'];
    button.append(vendor, label);
    button.addEventListener('click', () => {
      if (selectedId === invoice.id) return;
      cancelRequest();
      selectedId = invoice.id;
      render();
      queue.querySelector('[aria-current="true"]').focus();
    });

    return button;
  }));
}

function render() {
  const invoice = invoices.find(item => item.id === selectedId);
  const record = currentRecord();
  const { status } = record;

  document.querySelector('#invoice-number').textContent = invoice.number;
  document.querySelector('#invoice-title').textContent = invoice.vendor;
  document.querySelector('#source').textContent = invoice.source;
  notice.textContent = messages[status];
  notice.dataset.tone = ['totals_mismatch', 'timeout', 'invalid_output', 'extractor_error'].includes(status)
    ? 'warning'
    : 'neutral';

  extractButton.disabled = status === 'loading' || status === 'approved';
  extractButton.textContent = status === 'loading' ? 'Extracting…' : 'Extract fields';
  manualButton.hidden = status === 'loading' || Boolean(record.values);
  form.hidden = !record.values;
  for (const name of fields) {
    field(name).value = record.values?.[name] ?? '';
    field(name).readOnly = status === 'approved';
  }
  if (!form.hidden) updateValidation(record);
  renderQueue();
}

function cancelRequest() {
  if (!activeRequest) return;
  activeRequest.controller.abort();
  const { invoiceId, previousRecord } = activeRequest;
  if (previousRecord) records.set(invoiceId, previousRecord);
  else records.delete(invoiceId);
  activeRequest = undefined;
}

extractButton.addEventListener('click', async () => {
  const invoiceId = selectedId;
  const previousRecord = records.get(invoiceId);
  const controller = new AbortController();
  const request = { invoiceId, previousRecord, controller };
  activeRequest = request;
  records.set(invoiceId, { status: 'loading' });
  render();

  let record;
  try {
    const response = await fetch('/api/extract', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ invoiceId }),
      signal: controller.signal,
    });

    if (!response.ok) throw new Error('Extraction failed');
    const { status, reason, draft } = await response.json();
    record = { status: status === 'ready' ? status : reason };
    if (draft) record = { ...record, values: formatDraft(draft), showValidation: true };
  } catch {
    record = { status: 'extractor_error' };
  }

  if (activeRequest !== request) return;
  activeRequest = undefined;
  records.set(invoiceId, record);
  render();
});

manualButton.addEventListener('click', () => {
  records.set(selectedId, { status: 'manual', values: formatDraft() });
  render();
  field('vendor').focus();
});

form.addEventListener('input', () => {
  const record = currentRecord();
  record.values = readFields();
  record.showValidation = true;
  updateValidation(record);
});

form.addEventListener('submit', event => {
  event.preventDefault();
  const record = currentRecord();
  if (record.status === 'approved') return;

  record.values = readFields();
  if (invoiceIssue(toDraft(record.values))) {
    record.showValidation = true;
    updateValidation(record);
    return;
  }

  records.set(selectedId, { status: 'approved', values: record.values });
  render();
});

render();
