import { AlertCircle, Check, ChevronDown, FileSearch, Link2, Sparkles } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { Candidate, Record } from '../../../domain/types.ts';
import { money, shortDate, percent } from '../../shared/lib/format.ts';
import { Button } from '../../shared/ui/Button.tsx';
import { client } from '../../shared/lib/client.ts';
import type { Explanation } from '../../shared/lib/client.ts';
import { ConfirmationDialog } from './ConfirmationDialog.tsx';

function ExplanationBox({ transferId, candidate }: { transferId: string; candidate: Candidate }) {
  const cancel = useRef<AbortController | null>(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<Explanation>();
  const [error, setError] = useState('');
  useEffect(() => () => cancel.current?.abort(), []);
  const load = async () => {
    setLoading(true);
    setError('');
    const controller = new AbortController();
    cancel.current = controller;
    try {
      setResult(await client.explain(transferId, candidate.payoutId, controller.signal));
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'Explanation unavailable.');
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  };
  return result ? (
    <div className="match-details__explanation" role="status">
      <strong>{result.origin === 'llm' ? 'AI explanation' : 'Evidence summary'}</strong><p>{result.text}</p>
    </div>
  ) : (
    <>
      <Button onClick={() => void load()} disabled={loading} variant="ghost">
        <Sparkles size={16} aria-hidden /> {loading ? 'Loading evidence…' : 'Explain match'}
      </Button>
      {error && <p className="match-details__error" role="alert">{error}</p>}
    </>
  );
}

export function MatchDetails({ record, busy, onConfirm }: {
  record: Record;
  busy: boolean;
  onConfirm: (transferId: string, payoutId: string) => void;
}) {
  const [payoutId, setPayout] = useState(record.candidates[0]?.payoutId);
  const [confirming, setConfirming] = useState(false);
  const candidate = record.candidates.find((item) => item.payoutId === payoutId) ?? record.candidates[0];
  const locked = record.status === 'confirmed';
  return (
    <aside className="match-details" aria-labelledby="details-title">
      <header className="match-details__heading">
        <div className="match-details__icon"><Link2 size={20} aria-hidden /></div>
        <div><h2 id="details-title">Match details</h2><p>{record.transfer.id} <span aria-hidden>·</span> {record.transfer.channel}</p></div>
      </header>
      {!candidate ? <div className="match-details__empty">
        <FileSearch size={28} aria-hidden /><h3>No candidate payouts</h3><p>Check the marketplace statement for this transfer.</p>
      </div> : (
        <>
          <div className="match-details__body">
            <div className="match-details__candidate">
              <div>
                <span className="match-details__label">{locked ? 'Confirmed payout' : 'Payout candidate'}</span>
                {record.candidates.length > 1 && !locked ? (
                  <label className="match-details__picker"><select aria-label="Payout candidate" value={candidate.payoutId}
                    onChange={(event) => setPayout(event.target.value)}>
                    {record.candidates.map((item) => <option value={item.payoutId} key={item.payoutId}>{item.payoutId} · {item.reference}</option>)}
                  </select><ChevronDown size={14} aria-hidden /></label>
                ) : <strong className="match-details__reference">{candidate.payoutId}</strong>}
              </div>
              <span className="match-details__score" title="Ranking score from a model trained on synthetic data">{percent(candidate.score)} score</span>
            </div>
            <div className="match-details__ledger">
              <h3>Payout breakdown</h3>
              <dl>
                <div><dt>Gross sales <small>({candidate.orderCount} orders)</small></dt><dd>{money(candidate.gross)}</dd></div>
                <div><dt>Marketplace fees</dt><dd>−{money(candidate.fees)}</dd></div>
                <div><dt>Refunds</dt><dd>−{money(candidate.refunds)}</dd></div>
                <div className="match-details__net"><dt>Net payout</dt><dd>{money(candidate.net)}</dd></div>
              </dl>
            </div>
            <dl className="match-details__evidence">
              <div><dt>Bank deposit</dt><dd>{money(record.transfer.amount)}</dd></div>
              <div><dt>Difference</dt><dd className={candidate.difference === 0 ? 'match-details__balanced' : 'match-details__variance'}>
                {candidate.difference === 0 && <Check size={15} aria-hidden />}{money(candidate.difference)}</dd></div>
              <div><dt>Order ledger</dt><dd>{candidate.matchedOrders} of {candidate.orderCount} verified</dd></div>
              <div><dt>Payout date</dt><dd>{shortDate(candidate.paidAt)}</dd></div>
            </dl>
            {!candidate.exactReference && <div className="match-details__callout">
              <AlertCircle size={17} aria-hidden /><div><strong>Bank reference differs</strong>
                <p>Statement has {candidate.reference}. Bank has {record.transfer.bankReference}.</p></div>
            </div>}
          </div>
          <footer className="match-details__footer">
            <ExplanationBox key={candidate.payoutId} transferId={record.transfer.id} candidate={candidate} />
            <Button variant="primary" disabled={busy || locked || !candidate.eligible} onClick={() => setConfirming(true)}>
              <Check size={17} aria-hidden />{locked ? 'Match confirmed' : 'Confirm match'}
            </Button>
          </footer>
          {confirming && <ConfirmationDialog transfer={record.transfer} candidate={candidate}
            onClose={() => setConfirming(false)} onConfirm={() => {
              setConfirming(false);
              onConfirm(record.transfer.id, candidate.payoutId);
            }} />}
        </>
      )}
    </aside>
  );
}
