import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Siren } from 'lucide-react';
import { useHistory, useOptions, useOverview } from '../api/hooks';
import { StressGauges, TimeChart } from '../components/charts';
import { SERIES } from '../lib/series';
import { Badge, Callout, Card, Empty, ErrorNote, PageHead, Provenance, Skeleton, Stat } from '../components/ui';
import { ago, label, num, pct } from '../lib/format';
import summary from '../data/research-summary.json';

export default function Overview() {
  const { data: o, error, isLoading, refetch } = useOverview();
  const history = useHistory(300);
  const options = useOptions();
  const threshold = options.data?.problem_threshold ?? 0.3;
  const d = o?.diagnosis;
  const t = o?.telemetry;
  const s = summary as unknown as Record<string, number>;

  return (
    <>
      <PageHead
        title="Operations overview"
        sub="Live health of this machine, what the models think is happening, and the latest incidents and fixes."
        actions={
          <>
            <Provenance kind="measured" />
            <Provenance kind="simulated" />
            <Provenance kind="candidate" />
          </>
        }
      />
      <ErrorNote error={error} retry={refetch} />

      <div className="stack">
        <AskBox />
        {/* Diagnosis banner */}
        {isLoading ? (
          <Skeleton h={84} />
        ) : d ? (
          <div
            className="card"
            style={{
              padding: '18px 20px',
              display: 'flex',
              gap: 16,
              alignItems: 'center',
              flexWrap: 'wrap',
              borderColor: d.problem ? 'color-mix(in srgb, var(--warn) 45%, transparent)' : undefined,
              background: d.problem ? 'var(--warn-soft)' : undefined,
            }}
          >
            {d.problem ? <Siren size={26} color="var(--warn)" aria-hidden /> : <CheckCircle2 size={26} color="var(--ok)" aria-hidden />}
            <div style={{ flex: '1 1 380px' }}>
              <div style={{ fontSize: 17, fontWeight: 600 }}>{d.summary}</div>
              <div className="small muted" style={{ marginTop: 2 }}>
                Classifier: <strong>{label(d.workload_type)}</strong> ({pct(d.confidence)} confidence) · alarm held {d.alarming_seconds}{' '}
                seconds
                {d.scenario && (
                  <>
                    {' '}
                    · optimiser scenario <span className="mono">{d.scenario}</span>
                  </>
                )}
              </div>
            </div>
            <Link to="/diagnosis" className="btn">
              Investigate <ArrowRight size={15} />
            </Link>
            {d.problem && (
              <Link to="/remediation" className="btn primary">
                Plan a fix
              </Link>
            )}
          </div>
        ) : (
          o?.not_ready?.diagnosis && <Callout tone="info">Diagnosis not ready yet: {o.not_ready.diagnosis}</Callout>
        )}

        <StressGauges
          stress={o?.stress}
          threshold={threshold}
          detail={
            t && {
              cpu: `${num(t.cpu_percent, 1)}% · ${t.cpu_count} cores · load ${num(t.load_avg_1m, 2)}`,
              memory: `${num(t.memory_percent, 1)}% · ${num(t.memory_used_gb, 2)} GB · swap ${num(t.swap_percent, 1)}%`,
              disk: `Read ${num(t.disk_read_mbps, 1)} · write ${num(t.disk_write_mbps, 1)} MB/s`,
              network: `${num(t.network_mbps, 2)} MB/s · ${num(t.network_packets_per_s, 0)} pkt/s`,
            }
          }
        />

        <div className="split">
          <Card
            title="CPU and memory, last 5 minutes"
            sub="One reading per second"
            right={
              <>
                <Provenance kind="measured" />
                <Link to="/telemetry" className="btn sm">
                  All metrics
                </Link>
              </>
            }
          >
            <TimeChart points={history.data?.points} series={[...SERIES.cpu, SERIES.memory[0]]} max={100} height={240} />
            <div className="legend" style={{ marginTop: 10 }}>
              <span>
                <i style={{ background: 'var(--chart-1)' }} />
                CPU %
              </span>
              <span>
                <i style={{ background: 'var(--chart-2)' }} />
                Memory %
              </span>
            </div>
          </Card>

          <Card title="Agent status" pad={false}>
            <dl className="kv card-body">
              <dt>Auto-watch</dt>
              <dd>{o ? <Badge tone={o.watching ? 'ok' : 'neutral'} dot>{o.watching ? 'Watching' : 'Stopped'}</Badge> : '—'}</dd>
              <dt>Fix mode</dt>
              <dd>
                {o ? (
                  <>
                    <span className="mono">{o.fix_mode}</span>{' '}
                    <Badge tone={o.auto_apply ? 'warn' : 'neutral'}>{o.auto_apply ? 'applies fixes' : 'dry run only'}</Badge>
                  </>
                ) : (
                  '—'
                )}
              </dd>
              <dt>Docker</dt>
              <dd>{o ? <Badge tone={o.docker_available ? 'ok' : 'neutral'}>{o.docker_available ? 'available' : 'not running'}</Badge> : '—'}</dd>
              <dt>Processes</dt>
              <dd className="mono">{t?.process_count ?? '—'}</dd>
              <dt>Problem threshold</dt>
              <dd className="mono">stress ≥ {threshold}</dd>
            </dl>
            {o && Object.keys(o.not_ready).length > 0 && (
              <div className="card-foot">
                {Object.entries(o.not_ready).map(([k, v]) => (
                  <div key={k}>
                    <strong>{k}:</strong> {v.length > 120 ? v.slice(0, 120) + '…' : v}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        <div className="grid cols-2">
          <Card
            title="Recent incidents"
            right={
              <Link to="/incidents" className="btn sm">
                View all
              </Link>
            }
            pad={false}
          >
            {o?.recent_incidents?.length ? (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>When</th>
                      <th>Source</th>
                      <th>Scenario</th>
                      <th>Worst resource</th>
                    </tr>
                  </thead>
                  <tbody>
                    {o.recent_incidents.map((i) => (
                      <tr key={i.id}>
                        <td>{ago(i.created_at)}</td>
                        <td>
                          <Badge>{i.source}</Badge>
                        </td>
                        <td className="mono">{i.scenario ?? '—'}</td>
                        <td>
                          {i.diagnosis?.stress ? (
                            <span className="mono">
                              {i.diagnosis.stress.worst_resource} {num(i.diagnosis.stress.worst, 2)}
                            </span>
                          ) : (
                            '—'
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <Empty>No incidents recorded yet.</Empty>
            )}
          </Card>

          <Card
            title="Recent fixes"
            right={
              <Link to="/remediation" className="btn sm">
                Remediation
              </Link>
            }
            pad={false}
          >
            {o?.recent_fixes?.length ? (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>When</th>
                      <th>Container</th>
                      <th>Status</th>
                      <th className="num">Stress before → after</th>
                    </tr>
                  </thead>
                  <tbody>
                    {o.recent_fixes.map((f) => (
                      <tr key={f.id}>
                        <td>{ago(f.created_at)}</td>
                        <td className="mono">{f.container}</td>
                        <td>
                          <Badge tone={f.status === 'kept' ? 'ok' : f.status === 'rolled_back' ? 'warn' : 'info'}>{label(f.status)}</Badge>
                        </td>
                        <td className="num">
                          {num(f.stress_before, 2)} → {num(f.stress_after, 2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <Empty>No fixes yet. Fixes run only on test workloads the agent started.</Empty>
            )}
          </Card>
        </div>

        <div>
          <div className="row between" style={{ margin: '8px 0 10px' }}>
            <h2 style={{ fontSize: 15 }}>From the V3.3 anomaly study</h2>
            <Link to="/research" className="small">
              Open the study →
            </Link>
          </div>
          <div className="grid cols-4">
            <Stat label="Samples analysed" value={Number(s.dataset_rows).toLocaleString('en-IN')} hint={`${s.workload_id_count} workload IDs`} />
            <Stat
              label="Flagged observations"
              value={Number(s.final_anomaly_count).toLocaleString('en-IN')}
              hint={`${num(s.final_anomaly_percent, 2)}% · score ≥ ${num(s.primary_threshold, 3)}`}
              tone="warn"
            />
            <Stat label="High-confidence" value={s.high_confidence_count} hint={`score ≥ ${num(s.high_confidence_threshold, 3)}`} />
            <Stat label="HDBSCAN clusters" value={s.hdbscan_clusters} hint={`noise ${num(s.hdbscan_noise_percent, 2)}%`} />
          </div>
        </div>
      </div>
    </>
  );
}

function AskBox() {
  const [q, setQ] = useState('');
  const go = useNavigate();
  return (
    <form
      className="card chat-form"
     
      onSubmit={(e) => {
        e.preventDefault();
        if (q.trim()) go(`/ask?q=${encodeURIComponent(q.trim())}`);
      }}
    >
      <label htmlFor="ask-home" className="sr-only">
        Ask about this computer
      </label>
      <input id="ask-home" className="input" maxLength={500} autoComplete="off" placeholder="Ask in plain words: why is my laptop slow?" value={q} onChange={(e) => setQ(e.target.value)} />
      <button className="btn primary" type="submit" disabled={!q.trim()}>
        Ask
      </button>
    </form>
  );
}
