import { CalendarDays, RefreshCw, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useAppDispatch, useAppSelector } from './store.ts';
import { pageTitles, Shell } from './Shell.tsx';
import type { Page } from './Shell.tsx';
import { ActivityPage } from '../features/activity/ActivityPage.tsx';
import { SourcesPage } from '../features/sources/SourcesPage.tsx';
import { clearNotice, loadWorkspace, saveMatch, scanWorkspace } from '../features/reconciliation/state.ts';
import { getFilteredRecords, TransferQueue } from '../features/reconciliation/TransferQueue.tsx';
import { MatchDetails } from '../features/reconciliation/MatchDetails.tsx';
import { Metrics } from '../features/reconciliation/Metrics.tsx';
import { Button } from '../shared/ui/Button.tsx';

const descriptions = {
  reconciliation: 'Match bank deposits to marketplace payouts and verified orders.',
  activity: 'Review recorded scans and confirmation decisions.',
  sources: 'Inspect the three ledgers used to reconcile marketplace payments.',
};

export function App() {
  const [page, setPage] = useState<Page>('reconciliation');
  const { snapshot, busy, notice, error, selected, filter, query } = useAppSelector((state) => state.reconciliation);
  const dispatch = useAppDispatch();
  useEffect(() => {
    void dispatch(loadWorkspace());
  }, [dispatch]);

  const visible = snapshot ? getFilteredRecords(snapshot.records, filter, query) : [];
  const active = visible.find((record) => record.transfer.id === selected) ?? visible[0];

  return (
    <Shell page={page} onNavigate={setPage}>
      <div className="page-header">
        <div>
          <h1>{page === 'reconciliation' ? 'Settlement reconciliation' : pageTitles[page]}</h1>
          <p>{descriptions[page]}</p>
        </div>
        {page === 'reconciliation' && <div className="page-header__actions">
          <span className="page-header__date"><CalendarDays size={16} aria-hidden /> Nov 25–30, 2026</span>
          <Button variant="primary" disabled={!snapshot || busy !== null} onClick={() => void dispatch(scanWorkspace())}>
            <RefreshCw size={17} className={busy === 'scan' ? 'button__spinner' : ''} aria-hidden />
            {busy === 'scan' ? 'Reconciling…' : 'Run reconciliation'}
          </Button>
        </div>}
      </div>
      {notice && <div className="feedback feedback--success" role="status">
        {notice}<Button variant="ghost" aria-label="Dismiss notice" onClick={() => dispatch(clearNotice())}><X size={16} /></Button>
      </div>}
      {error && <div className="feedback feedback--error" role="alert">
        {error}<Button variant="ghost" onClick={() => void dispatch(loadWorkspace())}>Reload data</Button>
      </div>}
      {!snapshot && !error && <div className="feedback" role="status">Loading workspace…</div>}
      {snapshot && page === 'reconciliation' && (
        <>
          <Metrics records={snapshot.records} />
          <div className="workspace-grid">
            <TransferQueue records={snapshot.records} selected={active?.transfer.id} />
            {active ? <MatchDetails key={active.transfer.id} record={active} busy={busy !== null}
              onConfirm={(transferId, payoutId) => void dispatch(saveMatch({ transferId, payoutId, revision: snapshot.revision }))} />
              : <aside className="match-details match-details__empty"><h2>Match details</h2><p>Select a transfer to view the evidence.</p></aside>}
          </div>
        </>
      )}
      {snapshot && page === 'activity' && <ActivityPage events={snapshot.events} />}
      {snapshot && page === 'sources' && <SourcesPage sources={snapshot.sources} />}
    </Shell>
  );
}
