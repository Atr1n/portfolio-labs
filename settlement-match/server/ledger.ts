import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { initialWorkspace, makeSources } from '../domain/fixtures.ts';
import { confirmMatch, reconcile, recordScan } from '../domain/reconciliation.ts';
import type { ConfirmInput, Workspace } from '../domain/types.ts';

export class Ledger {
  readonly #database: DatabaseSync;
  readonly #sources = makeSources();

  constructor(path: string) {
    if (path !== ':memory:') mkdirSync(dirname(path), { recursive: true });
    this.#database = new DatabaseSync(path);
    this.#database.exec(`
      PRAGMA busy_timeout = 3000;
      PRAGMA journal_mode = WAL;
      CREATE TABLE IF NOT EXISTS workspace (id INTEGER PRIMARY KEY CHECK (id = 1), snapshot TEXT NOT NULL);
    `);
    this.#database.prepare('INSERT OR IGNORE INTO workspace (id, snapshot) VALUES (1, ?)').run(JSON.stringify(initialWorkspace()));
  }

  #read(): Workspace {
    const row = this.#database.prepare('SELECT snapshot FROM workspace WHERE id = 1').get();
    if (typeof row?.snapshot !== 'string') throw new Error('Workspace is unavailable.');
    return JSON.parse(row.snapshot) as Workspace;
  }

  #update(update: (workspace: Workspace) => Workspace) {
    this.#database.exec('BEGIN IMMEDIATE');
    try {
      const current = this.#read();
      const next = update(current);
      if (next !== current) {
        this.#database.prepare('UPDATE workspace SET snapshot = ? WHERE id = 1').run(JSON.stringify(next));
      }
      const result = reconcile(this.#sources, next);
      this.#database.exec('COMMIT');
      return result;
    } catch (error) {
      this.#database.exec('ROLLBACK');
      throw error;
    }
  }

  snapshot() {
    return reconcile(this.#sources, this.#read());
  }

  confirm(input: ConfirmInput) {
    return this.#update((workspace) => confirmMatch(this.#sources, workspace, input, new Date().toISOString()));
  }

  scan() {
    return this.#update((workspace) => recordScan(workspace, new Date().toISOString()));
  }

  close() {
    this.#database.close();
  }
}
