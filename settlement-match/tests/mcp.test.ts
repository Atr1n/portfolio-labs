import assert from 'node:assert/strict';
import test from 'node:test';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

test('exposes transfer evidence over MCP without mutation tools', async () => {
  const client = new Client({ name: 'settlement-test', version: '1.0.0' });
  const transport = new StdioClientTransport({
    command: process.execPath,
    args: ['server/mcp.ts'],
    env: { SETTLEMENT_DB: ':memory:' },
    stderr: 'pipe',
  });
  await client.connect(transport);
  try {
    const { tools } = await client.listTools();
    assert.deepEqual(tools.map((tool) => tool.name), ['list_open_transfers', 'get_match_evidence']);
    assert.ok(tools.every((tool) => tool.annotations?.readOnlyHint === true));
    const evidence = await client.callTool({ name: 'get_match_evidence', arguments: { transferId: 'TRF-1048' } });
    assert.equal(evidence.isError ?? false, false);
    assert.equal((evidence.structuredContent as { status?: string } | undefined)?.status, 'review');
  } finally {
    await client.close();
  }
});
