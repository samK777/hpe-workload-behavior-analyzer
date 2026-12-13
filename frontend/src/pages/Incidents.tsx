import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Pause, Play, RefreshCw, X } from 'lucide-react';
import { useIncident, useIncidents, useReportIncident, useWatch, useWatchAction } from '../api/hooks';
import { Badge, Card, Empty, ErrorNote, PageHead, Provenance, Skeleton } from '../components/ui';
import { StressGauges } from '../components/charts';
import { ago, label, num, when } from '../lib/format';

export default function Incidents() {
  const list = useIncidents();
  const watch = useWatch();
  const act = useWatchAction();
  const report = useReportIncident();
  const [text, setText] = useState('');
  const [selected, setSelected] = useState<string | null>(null);
  const w = watch.data;

  return (
    <>
      <PageHead
        title="Incidents"
        sub="Problems the auto-watch found, and problems people reported. Each one is saved with the readings and diagnosis of that moment."
      />
      <div className="split">
        <Card
          title="Incident log"
          sub={list.data ? `${list.data.incidents.length} recorded` : undefined}
          pad={false}
        >
          <ErrorNote error={list.error} retry={list.refetch} />
          {list.isLoading ? (
            <div className="card-body">
              <Skeleton h={160} />
            </div>
          ) : list.data?.incidents.length ? (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Opened</th>
                    <th>Source</th>
                    <th>Scenario</th>
                    <th>Above threshold</th>
                    <th className="num">Worst stress</th>
                  </tr>
                </thead>
                <tbody>
                  {list.data.incidents.map((i) => (
                    <tr
                      key={i.id}
                      className={`clickable ${selected === i.id ? 'selected' : ''}`}
                      onClick={() => setSelected(i.id)}
                      tabIndex={0}
                      onKeyDown={(e) => e.key === 'Enter' && setSelected(i.id)}
                    >
                      <td>
                        <div>{when(i.created_at)}</div>
                        <div className="small muted">{ago(i.created_at)}</div>
                      </td>
                      <td>
                        <Badge tone={i.source === 'auto' ? 'brand' : 'info'}>{i.source === 'auto' ? 'Auto-watch' : label(i.source)}</Badge>
                      </td>
                      <td className="mono">{i.scenario ?? '—'}</td>
                      <td>{i.diagnosis?.above_theta?.join(', ') || '—'}</td>
                      <td className="num" style={{ color: (i.diagnosis?.stress?.worst ?? 0) >= 0.3 ? 'var(--warn)' : undefined }}>
                        {num(i.diagnosis?.stress?.worst, 2)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <Empty>No incidents yet. The auto-watch opens one when stress stays above 0.30 for three checks in a row.</Empty>
          )}
        </Card>

        <div className="stack">
          <Card
            title="Auto-watch"
            right={w && <Badge tone={w.running ? 'ok' : 'neutral'} dot>{w.running ? 'Running' : 'Stopped'}</Badge>}
          >
            {w ? (
              <>
                <dl className="kv">
                  <dt>Checks</dt>
                  <dd>
                    every {w.every_s} s, confirmed after {w.confirm_samples} in a row
                  </dd>
                  <dt>Last check</dt>
                  <dd>{w.last ? `${ago(w.last.at)} · worst ${w.last.stress.worst_resource} ${num(w.last.stress.worst, 2)}` : '—'}</dd>
                  <dt>Streak</dt>
                  <dd className="mono">{w.last?.streak ?? 0}</dd>
                  <dt>Detects by</dt>
                  <dd className="small">{w.detected_by}</dd>
                </dl>
                <div className="row mt">
                  {w.running ? (
                    <button className="btn" onClick={() => act.mutate('stop')} disabled={act.isPending}>
                      <Pause size={15} /> Stop watching
                    </button>
                  ) : (
                    <button className="btn primary" onClick={() => act.mutate('start')} disabled={act.isPending}>
                      <Play size={15} /> Start watching
                    </button>
                  )}
                  <button className="btn" onClick={() => act.mutate('check')} disabled={act.isPending}>
                    <RefreshCw size={15} /> Check now
                  </button>
                </div>
                <ErrorNote error={act.error} />
              </>
            ) : (
              <Skeleton h={120} />
            )}
          </Card>

          <Card title="Report a problem" sub="Saved with the live readings and the diagnosis at this moment">
            <form
              className="stack"
              style={{ gap: 10 }}
              onSubmit={(e) => {
                e.preventDefault();
                if (text.trim()) report.mutate({ text: text.trim(), source: 'manual' }, { onSuccess: () => setText('') });
              }}
            >
              <div className="field">
                <label htmlFor="incident-text">What are you seeing?</label>
                <textarea
                  id="incident-text"
                  className="textarea"
                  rows={3}
                  placeholder="For example: the build server feels slow since 14:00"
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                />
              </div>
              <div className="row">
                <button className="btn primary" type="submit" disabled={!text.trim() || report.isPending}>
                  {report.isPending ? 'Saving…' : 'Report incident'}
                </button>
                {report.isSuccess && <Badge tone="ok">Saved</Badge>}
              </div>
              <ErrorNote error={report.error} />
            </form>
          </Card>
        </div>
      </div>
      {selected && <IncidentDrawer id={selected} onClose={() => setSelected(null)} />}
    </>
  );
}

function IncidentDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { data: i, error, refetch } = useIncident(id);
  const t = i?.telemetry;
  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="incident-title">
        <div className="card-head">
          <div>
            <h2 id="incident-title">Incident</h2>
            <div className="sub mono">{id}</div>
          </div>
          <div className="right">
            <button className="btn icon ghost" aria-label="Close" onClick={onClose}>
              <X size={18} />
            </button>
          </div>
        </div>
        <div className="drawer-body stack">
          <ErrorNote error={error} retry={refetch} />
          {!i ? (
            <Skeleton h={300} />
          ) : (
            <>
              <dl className="kv">
                <dt>Opened</dt>
                <dd>{when(i.created_at)}</dd>
                <dt>Source</dt>
                <dd>{i.source}</dd>
                <dt>Scenario</dt>
                <dd className="mono">{i.scenario ?? '—'}</dd>
                <dt>Severity</dt>
                <dd>{i.severity ?? 'not set'}</dd>
                {i.diagnosis?.user_text && (
                  <>
                    <dt>Reported text</dt>
                    <dd>“{i.diagnosis.user_text}”</dd>
                  </>
                )}
              </dl>
              {i.diagnosis?.stress && (
                <div style={{ transform: 'scale(0.98)' }}>
                  <div className="label" style={{ marginBottom: 8 }}>
                    Stress when opened <Provenance kind="measured" />
                  </div>
                  <StressGauges stress={i.diagnosis.stress} />
                </div>
              )}
              {t && (
                <Card title="Readings when opened">
                  <dl className="kv">
                    <dt>CPU</dt>
                    <dd className="mono">{num(t.cpu_percent, 1)}%</dd>
                    <dt>Memory</dt>
                    <dd className="mono">{num(t.memory_percent, 1)}%</dd>
                    <dt>Disk</dt>
                    <dd className="mono">
                      {num(t.disk_read_mbps, 2)} / {num(t.disk_write_mbps, 2)} MB/s
                    </dd>
                    <dt>Load (1 min)</dt>
                    <dd className="mono">{num(t.load_avg_1m, 2)}</dd>
                  </dl>
                </Card>
              )}
              <Card title="Fixes tried" pad={false}>
                {i.fixes?.length ? (
                  <table className="table">
                    <tbody>
                      {i.fixes.map((f) => (
                        <tr key={f.id}>
                          <td className="mono">{f.container}</td>
                          <td>
                            <Badge tone={f.status === 'kept' ? 'ok' : 'warn'}>{label(f.status)}</Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <Empty>
                    No fix tried yet. <Link to="/remediation">Plan one</Link>
                  </Empty>
                )}
              </Card>
            </>
          )}
        </div>
      </aside>
    </>
  );
}
