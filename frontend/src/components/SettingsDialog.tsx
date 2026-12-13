import { useState } from 'react';
import { X } from 'lucide-react';
import { useQueryClient } from '@tanstack/react-query';
import { DEFAULT_API, connection, getApiUrl, probeBackend, setApiUrl } from '../api/client';
import { Callout } from './ui';

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const [url, setUrl] = useState(getApiUrl());
  const [state, setState] = useState<'idle' | 'testing' | 'ok' | 'fail'>('idle');
  const qc = useQueryClient();

  async function save() {
    setApiUrl(url.trim());
    setState('testing');
    const ok = await probeBackend();
    setState(ok ? 'ok' : 'fail');
    if (ok) qc.invalidateQueries();
  }

  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} />
      <div className="drawer" role="dialog" aria-modal="true" aria-labelledby="settings-title">
        <div className="card-head">
          <h2 id="settings-title">Connection settings</h2>
          <div className="right">
            <button className="btn icon ghost" aria-label="Close" onClick={onClose}>
              <X size={18} />
            </button>
          </div>
        </div>
        <div className="drawer-body stack">
          <div className="field">
            <label htmlFor="api-url">Backend URL</label>
            <input id="api-url" className="input mono" value={url} onChange={(e) => setUrl(e.target.value)} />
            <span className="small muted">
              Default <span className="mono">{DEFAULT_API}</span>. Start it with{' '}
              <span className="mono">uvicorn app.main:app --port 8000</span> in <span className="mono">backend/</span>.
            </span>
          </div>
          <div className="row">
            <button className="btn primary" onClick={save} disabled={state === 'testing'}>
              {state === 'testing' ? 'Testing…' : 'Save and connect'}
            </button>
            <button
              className="btn"
              onClick={() => {
                connection.set(true, true);
                qc.invalidateQueries();
                onClose();
              }}
            >
              Use demo data
            </button>
          </div>
          {state === 'ok' && <Callout tone="ok">Connected. Live data is loading.</Callout>}
          {state === 'fail' && (
            <Callout tone="warn">
              No answer from {url}. Check the backend is running, and if the frontend is served from another address, add that address to
              CORS_ORIGINS in backend/.env.
            </Callout>
          )}
          <Callout tone="info" title="About demo mode.">
            When the backend can't be reached, every page uses responses recorded from the real backend on 13 Dec 2026, including a CPU
            saturation incident. Actions such as applying fixes are turned off.
          </Callout>
        </div>
      </div>
    </>
  );
}
