import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { Provider } from 'react-redux';
import { App } from './app/App.tsx';
import { store } from './app/store.ts';
import './app/global.css';
import './app/shell.css';
import './features/reconciliation/reconciliation.css';
import './features/activity/activity.css';
import './features/sources/sources.css';

const container = document.getElementById('root');
if (!container) throw new Error('Missing application root.');
createRoot(container).render(<StrictMode><Provider store={store}><App /></Provider></StrictMode>);
