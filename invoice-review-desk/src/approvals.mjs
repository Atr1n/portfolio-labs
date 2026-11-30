import { DatabaseSync } from 'node:sqlite';

export function openApprovals(databasePath) {
  const database = new DatabaseSync(databasePath);

  try {
    database.exec(`
      PRAGMA busy_timeout = 5000;

      CREATE TABLE IF NOT EXISTS approvals (
        invoice_id TEXT PRIMARY KEY,
        vendor TEXT NOT NULL,
        number TEXT NOT NULL,
        subtotal INTEGER NOT NULL,
        tax INTEGER NOT NULL,
        total INTEGER NOT NULL,
        approved_at TEXT NOT NULL,
        CHECK (subtotal >= 0 AND tax >= 0 AND total = subtotal + tax)
      ) STRICT;
    `);

    const fields = 'invoice_id AS invoiceId, vendor, number, subtotal, tax, total, approved_at AS approvedAt';
    const list = database.prepare(`SELECT ${fields} FROM approvals ORDER BY invoice_id`);
    const find = database.prepare(`SELECT ${fields} FROM approvals WHERE invoice_id = ?`);
    const insert = database.prepare(`
      INSERT INTO approvals (invoice_id, vendor, number, subtotal, tax, total, approved_at)
      VALUES (?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(invoice_id) DO NOTHING
      RETURNING ${fields}
    `);

    return {
      list: () => list.all(),
      save(invoiceId, draft) {
        const { vendor, number, subtotal, tax, total } = draft;
        const inserted = insert.get(invoiceId, vendor, number, subtotal, tax, total, new Date().toISOString());
        if (inserted) return { status: 'created', approval: inserted };

        const approval = find.get(invoiceId);
        const sameDraft = Object.entries(draft).every(([key, value]) => approval[key] === value);
        return { status: sameDraft ? 'replayed' : 'conflict', approval };
      },
      close: () => database.close(),
    };
  } catch (error) {
    database.close();
    throw error;
  }
}
