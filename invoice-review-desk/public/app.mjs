import { invoiceIssue, invoices, isInvoiceDraft, parseMoney } from '/src/invoices.mjs';

const queue = document.querySelector('#queue');
const form = document.querySelector('#review-form');
const extractButton = document.querySelector('#extract');
const manualButton = document.querySelector('#manual');
const approveButton = document.querySelector('#approve');
const retryLoad = document.querySelector('#retry-load');
const notice = document.querySelector('#notice');
const validation = document.querySelector('#validation');
const fields = ['vendor', 'number', 'subtotal', 'tax', 'total'];
const records = new Map();
const queueItems = new Map();
const requestTimeoutMs = 8_000;

let selectedId = invoices[0].id;
let activeRequest;
let loadState = 'loading';

const messages = {
  empty: 'Extract the fields or enter them from the source invoice.',
  loading: 'Extracting invoice fields…',
  ready: 'Compare the extracted fields with the source invoice.',
  manual: 'Enter and verify the fields against the source invoice.',
  totals_mismatch: 'The extracted amounts do not balance. Check the total against the source invoice.',
  timeout: 'Extraction timed out. You can enter the fields manually or try again.',
  invalid_output: 'Extraction returned incomplete fields. You can enter them manually.',
  extractor_error: 'Extraction could not finish. You can enter the fields manually or try again.',
  saving: 'Saving approval…',
  approved: 'Approval saved.',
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
  saving: 'Saving approval',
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
  approveButton.disabled = Boolean(issue) || isLocked(record.status);
}

function isLocked(status) {
  return status === 'saving' || status === 'approved';
}

function renderQueue() {
  const approved = [...records.values()].filter(record => record.status === 'approved').length;
  document.querySelector('#queue-count').textContent = loadState === 'ready'
    ? `${approved} of ${invoices.length} approved`
    : `${invoices.length} invoices`;

  for (const [id, { button, label }] of queueItems) {
    if (id === selectedId) button.setAttribute('aria-current', 'true');
    else button.removeAttribute('aria-current');
    label.textContent = loadState === 'ready' ? labels[records.get(id)?.status ?? 'empty'] : '';
  }
}

function buildQueue() {
  for (const invoice of invoices) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'queue-item';

    const vendor = document.createElement('strong');
    vendor.textContent = invoice.vendor;
    const label = document.createElement('span');
    button.append(vendor, label);
    button.addEventListener('click', () => {
      if (selectedId === invoice.id) return;
      cancelRequest();
      selectedId = invoice.id;
      render();
    });

    queueItems.set(invoice.id, { button, label });
    queue.append(button);
  }
}

function render() {
  const invoice = invoices.find(item => item.id === selectedId);
  const record = currentRecord();
  const { status } = record;

  document.querySelector('#invoice-number').textContent = invoice.number;
  document.querySelector('#invoice-title').textContent = invoice.vendor;
  document.querySelector('#source').textContent = invoice.source;
  const loaded = loadState === 'ready';
  const loadMessage = loadState === 'loading' ? 'Loading saved approvals…' : 'Could not load saved approvals.';
  const nextNotice = loaded ? record.feedback ?? messages[status] : loadMessage;
  if (notice.textContent !== nextNotice) notice.textContent = nextNotice;
  const warning = loadState === 'failed' || record.feedback ||
    ['totals_mismatch', 'timeout', 'invalid_output', 'extractor_error'].includes(status);
  notice.dataset.tone = warning ? 'warning' : 'neutral';
  retryLoad.hidden = loadState !== 'failed';
  extractButton.disabled = !loaded || status === 'loading' || isLocked(status);
  extractButton.textContent = status === 'loading' ? 'Extracting…' : 'Extract fields';
  manualButton.hidden = !loaded || status === 'loading' || Boolean(record.values);
  form.hidden = !record.values;
  approveButton.textContent = status === 'saving' ? 'Saving…' : 'Approve invoice';
  for (const name of fields) {
    field(name).value = record.values?.[name] ?? '';
    field(name).readOnly = isLocked(status);
  }
  if (!form.hidden) updateValidation(record);
  renderQueue();
}

function approvedRecord(approval, feedback) {
  return { status: 'approved', values: formatDraft(approval), feedback };
}

async function loadApprovals() {
  loadState = 'loading';
  render();

  try {
    const response = await fetch('/api/approvals', { signal: AbortSignal.timeout(requestTimeoutMs) });
    if (!response.ok) throw new Error('Could not load approvals');

    const { approvals } = await response.json();
    if (!Array.isArray(approvals) || approvals.some(approval =>
      !isInvoiceDraft(approval) || !queueItems.has(approval.invoiceId)
    )) throw new Error('Invalid approvals response');

    for (const approval of approvals) records.set(approval.invoiceId, approvedRecord(approval));
    loadState = 'ready';
  } catch {
    loadState = 'failed';
  }

  render();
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
      signal: AbortSignal.any([controller.signal, AbortSignal.timeout(requestTimeoutMs)]),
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
  if (record.feedback) {
    delete record.feedback;
    notice.textContent = messages[record.status];
    notice.dataset.tone = record.status === 'totals_mismatch' ? 'warning' : 'neutral';
  }
  updateValidation(record);
});

form.addEventListener('submit', async event => {
  event.preventDefault();
  const invoiceId = selectedId;
  const record = currentRecord();
  if (loadState !== 'ready' || isLocked(record.status) || !record.values) return;

  record.values = readFields();
  const draft = toDraft(record.values);
  if (invoiceIssue(draft)) {
    record.showValidation = true;
    updateValidation(record);
    return;
  }

  records.set(invoiceId, { status: 'saving', values: record.values });
  render();

  let result;
  try {
    const response = await fetch(`/api/invoices/${invoiceId}/approval`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(draft),
      signal: AbortSignal.timeout(requestTimeoutMs),
    });
    if (!response.ok && response.status !== 409) throw new Error('Could not save approval');

    const { approval } = await response.json();
    if (!isInvoiceDraft(approval) || approval.invoiceId !== invoiceId) {
      throw new Error('Invalid approval response');
    }

    const feedback = response.status === 409
      ? 'This invoice was already approved with different fields. The saved values are shown below.'
      : undefined;
    result = approvedRecord(approval, feedback);
  } catch {
    result = { ...record, feedback: 'Could not confirm the approval. You can retry with the same values.' };
  }

  records.set(invoiceId, result);
  if (selectedId === invoiceId) render();
  else renderQueue();
});

retryLoad.addEventListener('click', loadApprovals);
buildQueue();
loadApprovals();
