import { useEffect, useRef } from 'react';
import { CircleCheck, X } from 'lucide-react';
import { Button } from '../../shared/ui/Button.tsx';
import { money } from '../../shared/lib/format.ts';
import type { Candidate, Transfer } from '../../../domain/types.ts';

interface Props {
  transfer: Transfer;
  candidate: Candidate;
  onClose: () => void;
  onConfirm: () => void;
}

export function ConfirmationDialog({ transfer, candidate, onClose, onConfirm }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog className="confirmation" ref={dialog} aria-labelledby="confirmation-title" onCancel={onClose}>
      <div className="confirmation__top">
        <span className="confirmation__icon"><CircleCheck size={23} aria-hidden /></span>
        <Button variant="ghost" aria-label="Close confirmation" onClick={onClose}><X size={19} /></Button>
      </div>
      <h2 id="confirmation-title">Confirm this match?</h2>
      <p>Link bank transfer <strong>{transfer.id}</strong> to payout <strong>{candidate.payoutId}</strong> for {money(transfer.amount)}. The decision will appear in Activity.</p>
      <div className="confirmation__actions">
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="primary" onClick={onConfirm}>Confirm match</Button>
      </div>
    </dialog>
  );
}
