import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';
import { Ledger } from './ledger.ts';

const ledger = new Ledger(process.env.SETTLEMENT_DB ?? '.data/settlement.sqlite');
const server = new McpServer({ name: 'settlement-match', version: '1.0.0' });
const annotations = { readOnlyHint: true, idempotentHint: true, openWorldHint: false };
const reply = (structuredContent: Record<string, unknown>) => ({
  structuredContent,
  content: [{ type: 'text' as const, text: JSON.stringify(structuredContent) }],
});

server.registerTool('list_open_transfers', {
  description: 'List synthetic bank transfers awaiting a settlement decision.',
  annotations,
  inputSchema: { limit: z.number().int().min(1).max(30).default(12) },
}, ({ limit }) => reply({
  transfers: ledger.snapshot().records.filter((item) => item.status !== 'confirmed')
    .slice(0, limit).map(({ transfer, status }) => ({ ...transfer, status })),
}));

server.registerTool('get_match_evidence', {
  description: 'Read candidate payout amounts, references and order-ledger check results for a transfer.',
  annotations,
  inputSchema: { transferId: z.string().regex(/^TRF-\d{4}$/) },
}, ({ transferId }) => {
  const record = ledger.snapshot().records.find((item) => item.transfer.id === transferId);
  return record
    ? reply({ ...record })
    : { isError: true, content: [{ type: 'text', text: 'Transfer not found.' }] };
});

const transport = new StdioServerTransport();
await server.connect(transport);
