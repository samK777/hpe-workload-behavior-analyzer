import { useState } from 'react';
import { CheckCircle2, CircleX, Play, RotateCcw, Square } from 'lucide-react';
import {
  useApplyFix,
  useChecked,
  useFixStatus,
  useFixes,
  useJob,
  useOptions,
  useRollback,
  useSetFixMode,
  useStartWorkload,
  useStopWorkload,
  useWorkloads,
} from '../api/hooks';
import type { FixMode, Settings } from '../api/types';
import { ApiError } from '../api/client';
import { Badge, Callout, Card, Empty, ErrorNote, PageHead, Provenance, Segmented, Skeleton } from '../components/ui';
import { explain } from '../lib/problems';
import { ago, cap, label, num, pct } from '../lib/format';

const KNOBS: (keyof Settings)[] = ['cpu_cap', 'mem_cap', 'io_cap', 'net_cap', 'workers', 'priority'];

export default function Remediation() {
  const options = useOptions();
  const status = useFixStatus();
  const setMode = useSetFixMode();
  const [scenario, setScenario] = useState('cpu_saturation');
  const [severity, setSeverity] = useState('high');
  const plan = useChecked(scenario, severity);
  const s = status.data;

  return (
    <>
      <PageHead
        title="Safe remediation"
        sub="Every fix passes the safety rules, runs only on test workloads the agent started itself, is measured, and is rolled back if the workload does not recover."
        actions={
          s && (
            <>
              <Badge tone={s.auto_apply ? 'warn' : 'neutral'}>{s.auto_apply ? 'AUTO_APPLY on: fixes change containers' : 'AUTO_APPLY off: dry runs only'}</Badge>
              <Segmented<FixMode>
                label="Fix mode"
                value={s.fix_mode}
                options={[
                  { value: 'manual', label: 'Report only' },
                  { value: 'approve', label: 'Approve each fix' },
                  { value: 'auto', label: 'Automatic' },
                ]}
                onChange={(m) => setMode.mutate(m)}
                disabled={setMode.isPending}
              />
            </>
          )
        }
      />
      <ErrorNote error={setMode.error} />

      <ol className="card steps" style={{ padding: '14px 18px', marginBottom: 16 }} aria-label="How a fix runs">
        {['Diagnose', 'Safety check', 'Approve', 'Apply and measure', 'Keep or roll back'].map((n, i) => (
          <li key={n} className={`step ${i < 2 ? 'done' : ''}`}>
            <span className="step-mark">{i < 2 ? '✓' : i + 1}</span>
            <span>
              <strong style={{ display: 'block' }}>{n}</strong>
              <span className="small muted">
                {
                  [
                    'Live models name the scenario',
                    "Member 3's rules check both optimisers",
                    s?.fix_mode === 'auto' ? 'Automatic in this mode' : 'A person confirms',
                    `Measured for up to ${s?.horizon_s ?? 120} s`,
                    'Rolled back if not recovered',
                  ][i]
                }
              </span>
            </span>
          </li>
        ))}
      </ol>

      {s && !s.docker.available && (
        <div style={{ marginBottom: 16 }}>
          <Callout tone="info" title="Docker isn't running on the backend machine.">
            Plans and safety checks work, but starting test workloads and applying fixes need Docker (on a Mac: colima start --cpu 2 --memory 2).
          </Callout>
        </div>
      )}

      <div className="split">
        <Card
          title="Checked plan"
          sub="Both optimisers' settings after the safety rules"
          right={
            <>
              <select className="select" aria-label="Scenario" value={scenario} onChange={(e) => setScenario(e.target.value)}>
                {(options.data?.scenarios ?? [scenario]).map((x) => (
                  <option key={x} value={x}>
                    {label(x)}
                  </option>
                ))}
              </select>
              <select className="select" aria-label="Severity" value={severity} onChange={(e) => setSeverity(e.target.value)}>
                {(options.data?.severities ?? [severity]).map((x) => (
                  <option key={x} value={x}>
                    {label(x)}
                  </option>
                ))}
              </select>
            </>
          }
          pad={false}
        >
          {plan.isLoading && (
            <div className="card-body">
              <Skeleton h={200} />
            </div>
          )}
          {plan.error && (
            <div className="card-body">
              <ErrorNote error={plan.error} retry={plan.refetch} />
            </div>
          )}
          {plan.data && (
            <>
              <div className="card-body row between">
                <div>
                  <div style={{ fontWeight: 600, fontSize: 15 }}>
                    {plan.data.approved ? <CheckCircle2 size={16} color="var(--ok)" style={{ verticalAlign: -3 }} /> : <CircleX size={16} color="var(--warn)" style={{ verticalAlign: -3 }} />}{' '}
                    {cap(plan.data.message)}
                  </div>
                  <div className="small muted">Predicted success {pct(plan.data.predicted_success)} </div>
                </div>
                <Provenance kind="simulated" />
              </div>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Setting</th>
                      {plan.data.checked.map((c) => (
                        <th key={c.source} className="num">
                          {c.name.split(',')[0]}
                        </th>
                      ))}
                      <th>Applied as</th>
                    </tr>
                  </thead>
                  <tbody>
                    {KNOBS.map((k) => (
                      <tr key={k}>
                        <td className="mono">{k}</td>
                        {plan.data!.checked.map((c) => (
                          <td
                            key={c.source}
                            className="num"
                            style={{ fontWeight: c.source === plan.data!.source ? 650 : 400, color: c.source === plan.data!.source ? 'var(--text)' : 'var(--text-3)' }}
                          >
                            {c.settings ? num(c.settings[k], k === 'workers' ? 0 : 3) : '—'}
                          </td>
                        ))}
                        <td className="small muted">{s?.how_each_setting_is_applied?.[k] ?? ''}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="card-body stack" style={{ gap: 8 }}>
                {plan.data.checked.map((c) => (
                  <div key={c.source} className="row" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}>
                    <Badge tone={c.passed ? 'ok' : 'danger'}>{c.decision}</Badge>
                    <div className="small">
                      <strong>{c.name}</strong>
                      {c.reasons.length > 0 && <span className="muted"> · {c.reasons.join('; ')}</span>}
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
        </Card>

        <Workloads plan={plan.data?.approved ? { scenario, severity } : null} />
      </div>

      <FixHistory />

    </>
  );
}

function Workloads({ plan }: { plan: { scenario: string; severity: string } | null }) {
  const options = useOptions();
  const workloads = useWorkloads();
  const start = useStartWorkload();
  const stop = useStopWorkload();
  const apply = useApplyFix();
  const [kind, setKind] = useState('cpu');
  const [intensity, setIntensity] = useState('high');
  const [jobId, setJobId] = useState<string | null>(null);
  const [needsReview, setNeedsReview] = useState<{ container: string; message: string } | null>(null);
  const dockerDown = (workloads.error as ApiError | null)?.code === 'docker_unavailable';

  function fix(container: string, approve_review = false) {
    setNeedsReview(null);
    apply.mutate(
      { container, ...(plan ?? {}), ...(approve_review ? { approve_review: true } : {}) },
      {
        onSuccess: (r) => setJobId(r.job_id),
        onError: (e) => {
          const err = e as ApiError;
          if (err.code === 'needs_review') setNeedsReview({ container, message: err.message });
        },
      },
    );
  }

  return (
    <div className="stack">
      <Card title="Test workloads" sub="The only containers the agent will ever change" pad={false}>
        <div className="card-body row">
          <select className="select" aria-label="Workload kind" value={kind} onChange={(e) => setKind(e.target.value)} disabled={dockerDown}>
            {(options.data?.workload_kinds ?? ['cpu']).map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
          <select className="select" aria-label="Intensity" value={intensity} onChange={(e) => setIntensity(e.target.value)} disabled={dockerDown}>
            {['low', 'medium', 'high'].map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
          <button className="btn primary" onClick={() => start.mutate({ kind, intensity })} disabled={dockerDown || start.isPending}>
            <Play size={14} /> {start.isPending ? 'Starting…' : 'Start'}
          </button>
        </div>
        <div className="card-body" style={{ paddingTop: 0 }}>
          <ErrorNote error={start.error} retry={() => start.mutate({ kind, intensity })} />
          <ErrorNote error={stop.error} />
        </div>
        {dockerDown ? (
          <Empty>{explain(workloads.error)}</Empty>
        ) : workloads.data?.workloads.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Container</th>
                  <th>Kind</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {workloads.data.workloads.map((w) => (
                  <tr key={w.container}>
                    <td className="mono">{w.container}</td>
                    <td>
                      {w.kind} · {w.intensity}
                    </td>
                    <td className="small">{w.status}</td>
                    <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                      <button className="btn sm primary" onClick={() => fix(w.container!)} disabled={apply.isPending}>
                        Fix
                      </button>{' '}
                      <button className="btn sm" aria-label={`Stop ${w.container}`} onClick={() => stop.mutate(w.container!)}>
                        <Square size={12} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>No test workloads running.</Empty>
        )}
      </Card>

      {needsReview && (
        <Callout tone="warn" title="No fix passed the safety rules.">
          {needsReview.message}{' '}
          <button className="btn sm" onClick={() => fix(needsReview.container, true)}>
            Approve and try the best one anyway
          </button>
        </Callout>
      )}
      {apply.error && (apply.error as ApiError).code !== 'needs_review' && <ErrorNote error={apply.error} />}
      {jobId && <FixJob id={jobId} />}
    </div>
  );
}

function FixJob({ id }: { id: string }) {
  const { data: job, error, refetch } = useJob<Record<string, any>>(id);
  if (!job) return error ? <ErrorNote error={error} retry={refetch} /> : <Skeleton h={100} />;
  const r = job.result;
  const p = job.progress;
  return (
    <Card title="Fix in progress" sub={<span className="mono">{id}</span>} right={<Badge tone={job.status === 'done' ? 'ok' : job.status === 'failed' ? 'danger' : 'info'}>{job.status}</Badge>}>
      {p && (
        <>
          <div className="progress">
            <div style={{ width: `${(p.done / p.total) * 100}%` }} />
          </div>
          <div className="small muted" style={{ marginTop: 4 }}>
            {p.text}
          </div>
        </>
      )}
      {job.error && <Callout tone="danger">{job.error}</Callout>}
      {(r?.rollback_error || r?.problem) && <Callout tone="warn">{r.rollback_error ?? r.problem}</Callout>}
      {r && (
        <dl className="kv mt">
          {r.dry_run && (
            <>
              <dt>Dry run</dt>
              <dd>Nothing was changed. It would set: {Object.keys(r.would_set ?? {}).join(', ')}</dd>
            </>
          )}
          {'recovered' in r && (
            <>
              <dt>Recovered</dt>
              <dd>{r.recovered ? <Badge tone="ok">Yes, in {num(r.recovery_time_s, 1)} s</Badge> : <Badge tone="warn">{r.rollback_error ? 'No, and the old settings could not be put back' : 'No, rolled back'}</Badge>}</dd>
            </>
          )}
          {r.stress_before && (
            <>
              <dt>Worst stress</dt>
              <dd className="mono">
                {num(r.stress_before.worst, 2)} → {r.stress_after ? num(r.stress_after.worst, 2) : '—'}
              </dd>
            </>
          )}
        </dl>
      )}
    </Card>
  );
}

function FixHistory() {
  const fixes = useFixes();
  const rollback = useRollback();
  return (
    <Card title="Fix history" sub="Newest first" right={<Provenance kind="measured" />} pad={false} className="mt">
      <ErrorNote error={rollback.error} />
      {fixes.data?.fixes.length ? (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>When</th>
                <th>Container</th>
                <th>Scenario</th>
                <th>Source</th>
                <th>Status</th>
                <th className="num">Stress before → after</th>
                <th className="num">Recovery</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {fixes.data.fixes.map((f) => (
                <tr key={f.id}>
                  <td>{ago(f.created_at)}</td>
                  <td className="mono">{f.container}</td>
                  <td className="mono">
                    {f.scenario ?? '—'} {f.severity && `· ${f.severity}`}
                  </td>
                  <td className="small">{f.source}</td>
                  <td>
                    <Badge tone={f.status === 'kept' ? 'ok' : f.status === 'rolled_back' ? 'warn' : 'info'}>{label(f.status)}</Badge>
                  </td>
                  <td className="num">
                    {num(f.stress_before, 2)} → {num(f.stress_after, 2)}
                  </td>
                  <td className="num">{f.recovery_time_s != null ? `${num(f.recovery_time_s, 1)} s` : '—'}</td>
                  <td style={{ textAlign: 'right' }}>
                    {f.status === 'kept' && (
                      <button className="btn sm" onClick={() => rollback.mutate(f.id)} disabled={rollback.isPending}>
                        <RotateCcw size={12} /> Undo
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty>No fixes recorded yet.</Empty>
      )}
    </Card>
  );
}
