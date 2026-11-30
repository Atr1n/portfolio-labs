import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { demoExtractor, extractInvoice } from './src/extractor.mjs';
import { invoices } from './src/invoices.mjs';

const assets = new Map([
  ['/', ['public/index.html', 'text/html']],
  ['/styles.css', ['public/styles.css', 'text/css']],
  ['/app.mjs', ['public/app.mjs', 'text/javascript']],
  ['/src/invoices.mjs', ['src/invoices.mjs', 'text/javascript']],
]);

function sendJson(response, status, body) {
  response.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  response.end(JSON.stringify(body));
}

async function readInvoiceId(request) {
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
    const body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    return typeof body?.invoiceId === 'string' ? body.invoiceId : null;
  } catch {
    return null;
  }
}

export function createApp({ extractor = demoExtractor, timeoutMs = 650 } = {}) {
  return createServer(async (request, response) => {
    try {
      const path = request.url.split('?')[0];

      if (path === '/api/extract') {
        if (request.method !== 'POST') {
          response.setHeader('Allow', 'POST');
          sendJson(response, 405, { status: 'method_not_allowed' });
          return;
        }

        const invoiceId = await readInvoiceId(request);
        const invoice = invoices.find(item => item.id === invoiceId);
        if (!invoice) {
          sendJson(response, 400, { status: 'invalid_input' });
          return;
        }

        const result = await extractInvoice(invoice, extractor, timeoutMs);
        sendJson(response, 200, result);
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
    } catch {
      sendJson(response, 500, { status: 'server_error' });
    }
  });
}

if (import.meta.main) {
  const port = Number(process.env.PORT ?? 3000);
  const server = createApp();
  server.listen(port, '127.0.0.1', () => {
    console.log(`Invoice Review Desk is running at http://127.0.0.1:${server.address().port}`);
  });
}
