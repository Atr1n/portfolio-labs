import { Activity, ArrowLeftRight, Database, LayoutList, MonitorCheck, ShieldCheck } from 'lucide-react';
import type { PropsWithChildren } from 'react';
import { isDemo } from '../shared/lib/client.ts';

export type Page = 'reconciliation' | 'activity' | 'sources';
const links = [
  { id: 'reconciliation', name: 'Reconciliation', Icon: LayoutList },
  { id: 'activity', name: 'Activity', Icon: Activity },
  { id: 'sources', name: 'Data sources', Icon: Database },
] as const;
export const pageTitles = {
  reconciliation: 'Reconciliation',
  activity: 'Activity',
  sources: 'Data sources',
};

export function Shell({ page, onNavigate, children }: PropsWithChildren<{
  page: Page;
  onNavigate: (page: Page) => void;
}>) {
  return (
    <div className="shell">
      <a className="shell__skip" href="#workspace">Skip to workspace</a>
      <aside className="sidebar">
        <button type="button" className="sidebar__brand" aria-label="Settlement Match home" onClick={() => onNavigate('reconciliation')}>
          <span><ArrowLeftRight size={21} strokeWidth={2.4} aria-hidden /></span>
          <div>Settlement<span>Match</span></div>
        </button>
        <nav className="sidebar__nav" aria-label="Workspace">
          <div className="sidebar__caption">Workspace</div>
          {links.map(({ id, name, Icon }) => <button type="button" key={id}
            className={`sidebar__link${page === id ? ' sidebar__link--active' : ''}`}
            aria-current={page === id ? 'page' : undefined} onClick={() => onNavigate(id)}>
            <Icon size={19} strokeWidth={1.8} aria-hidden />{name}
          </button>)}
        </nav>
        <div className="sidebar__profile"><span>FO</span><div><strong>Finance Ops</strong><small>Settlement workspace</small></div></div>
      </aside>
      <div className="shell__content">
        <header className="topbar">
          <span className="topbar__path"><span>Finance operations</span><span aria-hidden>/</span><strong>{pageTitles[page]}</strong></span>
          <span className="topbar__environment">{isDemo ? <MonitorCheck size={16} aria-hidden /> : <ShieldCheck size={16} aria-hidden />}
            {isDemo ? 'Demo workspace' : 'Local workspace'}
          </span>
        </header>
        <main id="workspace" className="shell__main">{children}</main>
      </div>
    </div>
  );
}
