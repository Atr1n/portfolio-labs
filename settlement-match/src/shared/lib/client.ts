import { initialWorkspace, makeSources } from '../../../domain/fixtures.ts';
import { confirmMatch, explainMatch, MatchError, reconcile, recordScan } from '../../../domain/reconciliation.ts';
import type { ConfirmInput, Snapshot, Workspace } from '../../../domain/types.ts';

export const isDemo = import.meta.env.VITE_DATA_MODE !== 'api';
const storageKey = 'settlement-match:workspace:v1';
const sources = makeSources();
let memory = initialWorkspace();

function read(): Workspace {
  try {
    const value = localStorage.getItem(storageKey);
    if (value) {
      const candidate = JSON.parse(value) as Workspace;
      if (Number.isSafeInteger(candidate.revision) && candidate.revision >= 0
        && Array.isArray(candidate.decisions) && Array.isArray(candidate.events)) {
        return candidate;
      }
    }
  } catch {
    return memory;
  }
  return memory;
}

async function update(operation: (workspace: Workspace) => Workspace) {
  const save = () => {
    memory = operation(read());
    try {
      localStorage.setItem(storageKey, JSON.stringify(memory));
    } catch {
      // The demo stays usable when browser storage is unavailable.
    }
    return reconcile(sources, memory);
  };
  return navigator.locks ? navigator.locks.request(storageKey, save) : save();
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, { signal: AbortSignal.timeout(12000), ...init });
  if (!response.ok) {
    const error = await response.json().catch(() => undefined);
    throw new MatchError(response.status, error?.error ?? 'The request failed. Please try again.');
  }
  return response.json() as Promise<T>;
}

export interface Explanation { origin: 'rules' | 'llm'; text: string }

export const client = {
  async load(): Promise<Snapshot> {
    return isDemo ? reconcile(sources, read()) : request('/workspace');
  },
  scan(): Promise<Snapshot> {
    return isDemo
      ? update((workspace) => recordScan(workspace, new Date().toISOString()))
      : request('/scans', { method: 'POST' });
  },
  confirm(input: ConfirmInput): Promise<Snapshot> {
    return isDemo
      ? update((workspace) => confirmMatch(sources, workspace, input, new Date().toISOString()))
      : request('/confirmations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
      });
  },
  async explain(transferId: string, payoutId: string, signal: AbortSignal): Promise<Explanation> {
    if (!isDemo) return request(`/transfers/${encodeURIComponent(transferId)}/payouts/${encodeURIComponent(payoutId)}/explanation`,
      { signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]) });
    const candidate = reconcile(sources, read()).records.find((item) => item.transfer.id === transferId)
      ?.candidates.find((item) => item.payoutId === payoutId);
    if (!candidate) throw new Error('Candidate not found.');
    return { origin: 'rules', text: explainMatch(candidate) };
  },
};
