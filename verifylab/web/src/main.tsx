import {
  ArrowDownRight, ArrowLeft, ArrowRight, Check, CheckCircle2, ChevronRight, CircleAlert,
  ClipboardList, Clock3, Plus, RefreshCw, ScanFace, Search, ShieldCheck, X,
} from "lucide-react";
import { StrictMode, useDeferredValue, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ApiError, api, message, reasonLabel, statusLabel, statuses,
  type Case, type CaseDetail, type CasePage, type Decision, type Status,
} from "./api";
import { Inspection } from "./Inspection";
import "./styles.css";

const pageSize = 12;
const dateTime = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const weight = (status: Status) => status === "approved" ? "verified" : status === "rejected" ? "flagged" : status;
const formatTime = (value: string) => dateTime.format(new Date(value));

function Badge({ status }: { status: Status }) {
  return <span className={"badge " + weight(status)}><i />{statusLabel[status]}</span>;
}

function Score({ label, value }: { label: string; value: number }) {
  return (
    <div className="score">
      <div><span>{label}</span><strong>{value.toFixed(3)}</strong></div>
      <div className="score-track" aria-hidden="true"><i style={{ width: Math.max(0, value) * 100 + "%" }} /></div>
    </div>
  );
}

function CasePanel({
  item, onClose, onDecided, onConflict,
}: {
  item: CaseDetail;
  onClose: () => void;
  onDecided: (result: CaseDetail) => void;
  onConflict: () => void;
}) {
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function decide(decision: Decision) {
    setPending(true);
    setError("");
    try {
      const next = await api<CaseDetail>("/cases/" + item.id + "/decision", {
        method: "POST",
        body: JSON.stringify({ decision, note: note.trim(), version: item.version }),
      });
      onDecided(next);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) onConflict();
      else setError(message(error));
    } finally {
      setPending(false);
    }
  }

  return (
    <aside className="card detail" aria-label="Case details">
      <header className="detail-header">
        <div>
          <span className="case-id">{item.id}</span>
          <h2>{item.reference}</h2>
        </div>
        <button type="button" className="icon-button" aria-label="Close case details" onClick={onClose}><X size={19} /></button>
      </header>
      <div className="case-meta"><Badge status={item.status} />{item.sample && <span className="sample">Sample case</span>}</div>
      <div className="outcome"><CircleAlert size={17} /><span>{reasonLabel[item.reason]}</span></div>
      <section>
        <h3>Verification signals</h3>
        <Score label="Face similarity" value={item.signals.similarity} />
        <Score label="Liveness score" value={item.signals.liveness} />
        <div className="runtime"><Clock3 size={14} /> Pipeline time <strong>{item.signals.latency_ms.toFixed(1)} ms</strong></div>
      </section>
      {item.status === "review" && (
        <section>
          <h3>Operator decision</h3>
          <label htmlFor="note" className="note-label">Decision note</label>
          <textarea id="note" rows={2} maxLength={500} placeholder="Record the basis for your decision…" value={note} onChange={(event) => setNote(event.target.value)} disabled={pending} />
          <div className="decision-actions">
            <button className="button secondary" disabled={pending || note.trim().length < 3} onClick={() => void decide("rejected")}>Reject</button>
            <button className="button primary" disabled={pending || note.trim().length < 3} onClick={() => void decide("approved")}><Check size={16} />Approve</button>
          </div>
          {error && <p className="form-error" role="alert">{error}</p>}
        </section>
      )}
      <section>
        <h3>Activity</h3>
        <ol className="timeline">
          {[...item.events].reverse().map((event) => (
            <li key={event.occurred_at + event.actor}>
              <div><strong>{statusLabel[event.status]}</strong><small>{formatTime(event.occurred_at)} · {event.actor}</small></div>
              {event.note && <p>{event.note}</p>}
            </li>
          ))}
        </ol>
      </section>
    </aside>
  );
}

function App() {
  const [view, setView] = useState<"queue" | "new">("queue");
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query);
  const [filter, setFilter] = useState<Status | "">("");
  const [offset, setOffset] = useState(0);
  const [reload, setReload] = useState(0);
  const [page, setPage] = useState<CasePage>();
  const [loading, setLoading] = useState(true);
  const [queueError, setQueueError] = useState("");
  const [selected, setSelected] = useState<string | null>();
  const [detail, setDetail] = useState<CaseDetail>();
  const [detailError, setDetailError] = useState("");
  const [notice, setNotice] = useState("");
  const selectedId = selected === undefined ? page?.cases[0]?.id : selected;

  useEffect(() => {
    if (view !== "queue") return;
    const controller = new AbortController();
    setLoading(true);
    setQueueError("");
    const params = new URLSearchParams({ q: deferredQuery, limit: String(pageSize), offset: String(offset) });
    if (filter) params.set("status", filter);
    api<CasePage>("/cases?" + params, { signal: controller.signal })
      .then((value) => { if (!controller.signal.aborted) setPage(value); })
      .catch((error) => { if (!controller.signal.aborted) setQueueError(message(error)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [view, deferredQuery, filter, offset, reload]);

  useEffect(() => {
    if (view !== "queue" || !selectedId) return;
    const controller = new AbortController();
    setDetailError("");
    api<CaseDetail>("/cases/" + selectedId, { signal: controller.signal })
      .then((value) => { if (!controller.signal.aborted) setDetail(value); })
      .catch((error) => { if (!controller.signal.aborted) setDetailError(message(error)); });
    return () => controller.abort();
  }, [view, selectedId, reload]);

  function switchView(next: "queue" | "new") {
    setNotice("");
    setView(next);
  }

  function select(item: Case) {
    setDetailError("");
    setSelected(item.id);
  }

  function created(item: CaseDetail) {
    setDetail(item);
    setSelected(item.id);
    setQuery("");
    setFilter("");
    setOffset(0);
    setReload((value) => value + 1);
    setNotice("Check complete for " + item.reference + ".");
    setView("queue");
  }

  const counts = page?.counts;
  const metrics = [
    { label: "Total cases", value: counts && Object.values(counts).reduce((sum, count) => sum + count, 0), icon: ClipboardList, tone: "blue" },
    { label: "Needs review", value: counts?.review, icon: Clock3, tone: "amber" },
    { label: "Verified or approved", value: counts && counts.verified + counts.approved, icon: CheckCircle2, tone: "green" },
    { label: "Flagged or rejected", value: counts && counts.flagged + counts.rejected, icon: CircleAlert, tone: "red" },
  ];

  return (
    <div className="app-shell">
      <a className="skip" href="#workspace">Skip to workspace</a>
      <aside className="sidebar">
        <div className="brand"><span><ScanFace size={24} /></span><strong>VerifyLab</strong></div>
        <nav aria-label="Workspace">
          <button className={view === "queue" ? "active" : ""} aria-current={view === "queue" ? "page" : undefined} onClick={() => switchView("queue")}><ClipboardList size={18} /> Case queue</button>
          <button className={view === "new" ? "active" : ""} aria-current={view === "new" ? "page" : undefined} onClick={() => switchView("new")}><ScanFace size={18} /> New verification</button>
        </nav>
        <div className="local-label"><ShieldCheck size={17} /> Local workspace</div>
      </aside>
      <main id="workspace">
        <div className="page-header">
          <div>
            {view === "new" && <button className="back" onClick={() => switchView("queue")}><ArrowLeft size={15} /> Case queue</button>}
            <h1>{view === "queue" ? "Verification queue" : "New verification"}</h1>
            <p>{view === "queue" ? "Monitor verification outcomes and resolve cases that need a decision." : "Compare a reference photo with a selfie and run a liveness check."}</p>
          </div>
          {view === "queue" && <button className="button primary" onClick={() => switchView("new")}><Plus size={18} /> New verification</button>}
        </div>
        {view === "new" ? <Inspection onCreated={created} /> : (
          <>
            <div className="metrics">
              {metrics.map(({ label, value, icon: Icon, tone }) => (
                <div className="card metric" key={label}>
                  <span className={"metric-icon " + tone}><Icon size={19} /></span>
                  <div><span>{label}</span><strong>{value ?? "–"}</strong></div>
                </div>
              ))}
            </div>
            {notice && <p className="notice" role="status">{notice}<button className="icon-button" onClick={() => setNotice("")} aria-label="Dismiss message"><X size={15} /></button></p>}
            <div className={"queue-grid" + (selectedId ? " with-detail" : "")}>
              <section className="card queue" aria-label="Cases">
                <header className="queue-header">
                  <div><h2>Cases</h2><span>{page?.total ?? 0} results</span></div>
                  <button className="icon-button refresh" aria-label="Refresh cases" title="Refresh" onClick={() => setReload((value) => value + 1)}><RefreshCw size={17} /></button>
                </header>
                <div className="toolbar">
                  <label className="search"><Search size={17} /><input placeholder="Search case or reference" aria-label="Search cases" value={query} maxLength={64} onChange={(event) => {
                    setQuery(event.target.value); setOffset(0); setSelected(undefined);
                  }} /></label>
                  <select className="filter" aria-label="Filter by status" value={filter} onChange={(event) => {
                    setFilter(event.target.value as Status | ""); setOffset(0); setSelected(undefined);
                  }}>
                    <option value="">All statuses</option>
                    {statuses.map((status) => <option value={status} key={status}>{statusLabel[status]}</option>)}
                  </select>
                </div>
                {queueError ? <p className="empty error" role="alert">{queueError}</p> : (
                  <>
                    <div className="table-wrap" aria-busy={loading}>
                      <table>
                        <thead><tr><th>Case</th><th>Status</th><th>Submitted <ArrowDownRight size={13} /></th><th><span className="sr-only">View</span></th></tr></thead>
                        <tbody>
                          {page?.cases.map((item) => (
                            <tr className={item.id === selectedId ? "selected" : ""} key={item.id} onClick={() => select(item)}>
                              <td><button className="case-link" aria-pressed={item.id === selectedId} onClick={() => select(item)}>{item.reference}</button><small>{item.id}{item.sample && " · Sample"}</small></td>
                              <td><Badge status={item.status} /></td>
                              <td className="date">{formatTime(item.created_at)}</td>
                              <td className="row-icon"><ChevronRight size={16} /></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {!page?.cases.length && <p className="empty">{loading ? "Loading cases…" : "No cases match your filters."}</p>}
                    <footer className="pagination">
                      <span>{page?.total ? (offset + 1) + "–" + (offset + page.cases.length) + " of " + page.total : "0 cases"}</span>
                      <div>
                        <button className="icon-button" aria-label="Previous page" disabled={loading || offset === 0} onClick={() => { setOffset(offset - pageSize); setSelected(undefined); }}><ArrowLeft size={16} /></button>
                        <button className="icon-button" aria-label="Next page" disabled={loading || !page || offset + pageSize >= page.total} onClick={() => { setOffset(offset + pageSize); setSelected(undefined); }}><ArrowRight size={16} /></button>
                      </div>
                    </footer>
                  </>
                )}
              </section>
              {selectedId && (
                detailError ? <p className="card empty error" role="alert">{detailError}</p> : detail?.id === selectedId ? (
                  <CasePanel key={detail.id + ":" + detail.version} item={detail} onClose={() => setSelected(null)}
                    onDecided={(item) => { setDetail(item); setReload((value) => value + 1); setNotice("Decision saved for " + item.reference + "."); }}
                    onConflict={() => { setReload((value) => value + 1); setNotice("This case changed in another session. Its latest status is shown."); }} />
                ) : <p className="card empty" role="status">Loading case…</p>
              )}
            </div>
          </>
        )}
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
