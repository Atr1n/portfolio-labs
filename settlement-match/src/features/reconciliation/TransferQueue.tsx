import { ChevronLeft, ChevronRight, ListFilter, Search } from 'lucide-react';
import { useState } from 'react';
import { useAppDispatch, useAppSelector } from '../../app/store.ts';
import type { Record } from '../../../domain/types.ts';
import { money, shortDate } from '../../shared/lib/format.ts';
import { Badge, statusLabels } from '../../shared/ui/Badge.tsx';
import { ChannelMark } from '../../shared/ui/ChannelMark.tsx';
import { changeFilter, changeQuery, selectTransfer } from './state.ts';
import type { Filter } from './state.ts';

const statuses: Filter[] = ['all', 'review', 'ready', 'confirmed', 'unmatched'];
const pageSize = 6;

export function getFilteredRecords(records: Record[], filter: Filter, query: string) {
  const normalized = query.trim().toLowerCase();
  return records.filter(({ transfer, status, candidates }) => (filter === 'all' || status === filter)
    && [transfer.id, transfer.bankReference, transfer.channel, ...candidates.map((item) => item.reference)]
      .some((value) => value.toLowerCase().includes(normalized)));
}

export function TransferQueue({ records, selected }: { records: Record[]; selected?: string }) {
  const { filter, query } = useAppSelector((state) => state.reconciliation);
  const dispatch = useAppDispatch();
  const [page, setPage] = useState(0);
  const filtered = getFilteredRecords(records, filter, query);
  const visiblePage = Math.min(page, Math.max(0, Math.ceil(filtered.length / pageSize) - 1));
  const start = visiblePage * pageSize;
  const end = Math.min(start + pageSize, filtered.length);
  const rows = filtered.slice(start, end);
  return (
    <section className="queue" aria-labelledby="queue-title">
      <div className="queue__heading">
        <div><h2 id="queue-title">Transfer queue</h2><p>Review marketplace deposits and confirm matches.</p></div>
        <span className="queue__count">{records.length} transfers</span>
      </div>
      <div className="queue__controls">
        <label className="queue__search">
          <Search size={17} aria-hidden />
          <input aria-label="Search transfers" value={query} onChange={(event) => {
            dispatch(changeQuery(event.target.value));
            setPage(0);
          }} placeholder="Search by transfer, reference or channel" />
        </label>
        <label className="queue__select">
          <ListFilter size={16} aria-hidden />
          <select aria-label="Filter by status" value={filter} onChange={(event) => {
            dispatch(changeFilter(event.target.value as Filter));
            setPage(0);
          }}>
            {statuses.map((item) => <option key={item} value={item}>{item === 'all' ? 'All statuses' : statusLabels[item]}</option>)}
          </select>
        </label>
      </div>
      {rows.length ? (
        <div className="queue__scroll">
          <table className="queue__table">
            <thead><tr><th scope="col">Bank transfer</th><th scope="col">Received</th><th scope="col">Amount</th><th scope="col">Status</th><th scope="col"><span className="visually-hidden">Open</span></th></tr></thead>
            <tbody>{rows.map((record) => {
              const transfer = record.transfer;
              return <tr key={transfer.id} className={selected === transfer.id ? 'queue__row queue__row--selected' : 'queue__row'}>
                <td><button className="queue__open" type="button" aria-pressed={selected === transfer.id}
                  onClick={() => dispatch(selectTransfer(transfer.id))}>
                  <ChannelMark channel={transfer.channel} /><span><strong>{transfer.id}</strong><small>{transfer.channel}</small></span>
                </button></td>
                <td className="queue__date">{shortDate(transfer.receivedAt)}</td>
                <td className="queue__amount">{money(transfer.amount)}</td>
                <td><Badge status={record.status} /></td>
                <td className="queue__arrow"><ChevronRight size={16} aria-hidden /></td>
              </tr>;
            })}</tbody>
          </table>
        </div>
      ) : <div className="queue__empty"><Search size={24} aria-hidden /><strong>No matching transfers</strong><p>Try a different reference or status.</p></div>}
      <div className="queue__footer">
        <span>{filtered.length ? `Showing ${start + 1}–${end} of ${filtered.length}` : '0 transfers'}</span>
        <div>
          <button type="button" aria-label="Previous page" disabled={visiblePage === 0} onClick={() => setPage(visiblePage - 1)}><ChevronLeft size={17} /></button>
          <button type="button" aria-label="Next page" disabled={end >= filtered.length} onClick={() => setPage(visiblePage + 1)}><ChevronRight size={17} /></button>
        </div>
      </div>
    </section>
  );
}
