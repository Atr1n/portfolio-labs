import { mkdir, readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { fileURLToPath } from 'node:url';
import { openApprovals } from './src/approvals.mjs';
import { demoExtractor, extractInvoice } from './src/extractor.mjs';
import { invoiceIssue, invoices } from './src/invoices.mjs';

const assets = new Map([
  ['/', ['public/index.html', 'text/html']],
  ['/styles.css', ['public/styles.css', 'text/css']],
  ['/app.mjs', ['public/app.mjs', 'text/javascript']],
  ['/src/invoices.mjs', ['src/invoices.mjs', 'text/javascript']],
]);
const invoiceById = new Map(invoices.map(invoice => [invoice.id, invoice]));

function sendJson(response, status, body) {
  response.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  response.end(JSON.stringify(body));
}

async function readJson(request) {
  const chunks = [];
  let size = 0;

  for await (const chunk of request.iterator({ destroyOnReturn: false })) {
    size += chunk.length;
    if (size > 4_096) {
      request.resume();
      return null;
    }
    chunks.push(chunk);
  }

  try {
    return JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } catch {
    return null;
  }
}

function requireMethod(request, response, method) {
  if (request.method === method) return true;

  response.setHeader('Allow', method);
  sendJson(response, 405, { status: 'method_not_allowed' });
  return false;
}

async function approveInvoice(request, response, invoiceId, approvals) {
  if (!invoiceById.has(invoiceId)) {
    sendJson(response, 404, { status: 'not_found' });
    return;
  }

  const mediaType = request.headers['content-type']?.split(';')[0].trim().toLowerCase();
  if (mediaType !== 'application/json') {
    sendJson(response, 415, { status: 'unsupported_media_type' });
    return;
  }

  const input = await readJson(request);
  const issue = invoiceIssue(input);
  if (issue) {
    sendJson(response, 400, { status: 'invalid_input', message: issue });
    return;
  }

  const { vendor, number, subtotal, tax, total } = input;
  const draft = { vendor: vendor.trim(), number: number.trim(), subtotal, tax, total };
  const { status, approval } = approvals.save(invoiceId, draft);
  const httpStatus = { created: 201, replayed: 200, conflict: 409 };

  sendJson(response, httpStatus[status], {
    status: status === 'conflict' ? 'already_approved' : 'approved',
    approval,
  });
}

export function createApp({
  extractor = demoExtractor,
  timeoutMs = 650,
  databasePath = ':memory:',
} = {}) {
  const approvals = openApprovals(databasePath);

  const server = createServer(async (request, response) => {
    try {
      const path = request.url.split('?')[0];

      if (path === '/api/extract') {
        if (!requireMethod(request, response, 'POST')) return;

        const body = await readJson(request);
        const invoice = invoiceById.get(body?.invoiceId);
        if (!invoice) {
          sendJson(response, 400, { status: 'invalid_input' });
          return;
        }

        sendJson(response, 200, await extractInvoice(invoice, extractor, timeoutMs));
        return;
      }

      if (path === '/api/approvals') {
        if (!requireMethod(request, response, 'GET')) return;
        sendJson(response, 200, { approvals: approvals.list() });
        return;
      }

      const approvalRoute = /^\/api\/invoices\/([^/]+)\/approval$/.exec(path);
      if (approvalRoute) {
        if (!requireMethod(request, response, 'PUT')) return;
        await approveInvoice(request, response, approvalRoute[1], approvals);
        return;
      }

      const asset = assets.get(path);
      if (request.method !== 'GET' || !asset) {
        sendJson(response, 404, { status: 'not_found' });
        return;
      }

      const [file, mimeType] = asset;
      const content = await readFile(new URL(file, import.meta.url));
      response.writeHead(200, { 'Content-Type': `${mimeType}; charset=utf-8` });
      response.end(content);
    } catch (error) {
      console.error('Request failed', error);
      sendJson(response, 500, { status: 'server_error' });
    }
  });

  server.once('close', () => approvals.close());
  return server;
}

if (import.meta.main) {
  const port = Number(process.env.PORT ?? 3000);
  const dataDirectory = new URL('./data/', import.meta.url);
  await mkdir(dataDirectory, { recursive: true });
  const databasePath = fileURLToPath(new URL('approvals.sqlite', dataDirectory));
  const server = createApp({ databasePath });
  server.listen(port, '127.0.0.1', () => {
    console.log(`Invoice Review Desk is running at http://127.0.0.1:${server.address().port}`);
  });
}
