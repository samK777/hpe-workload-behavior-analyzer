import { useMemo, useState } from 'react';
import { CartesianGrid, ComposedChart, Line, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from 'recharts';
import { useJob, useJobs, useOptimise, useOptions, useRecommendations, useTrials } from '../api/hooks';
import type { OptimiseResult, Settings } from '../api/types';
import { Badge, Callout, Card, Empty, ErrorNote, PageHead, Provenance, Skeleton } from '../components/ui';
import { ago, label, num, pct } from '../lib/format';

const KNOBS: (keyof Settings)[] = ['cpu_cap', 'mem_cap', 'io_cap', 'net_cap', 'workers', 'priority'];

export default function Optimiser() {
  const options = useOptions();
  const jobs = useJobs();
  const run = useOptimise();
  const [form, setForm] = useState({ scenario: 'cpu_saturation', severity: 'high', method: 'bo', budget: 100 });
  const [picked, setJobId] = useState<string | null>(null);
  const optJobs = (jobs.data?.jobs ?? []).filter((j) => j.kind === 'optimise');
  const jobId = picked ?? optJobs[0]?.id ?? null;

  const o = options.data;
  return (
    <>
      <PageHead
        title="Optimiser"
        sub="Search for container settings that bring a stressed workload back to healthy. Everything here is a prediction of the simulator, never a measurement."
        actions={<Provenance kind="simulated" />}
      />
      <div className="split">
        <Card title="New search">
          <form
            className="grid cols-2"
            onSubmit={(e) => {
              e.preventDefault();
              run.mutate(form, { onSuccess: (r) => setJobId(r.job_id) });
            }}
          >
            <div className="field">
              <label htmlFor="o-scn">Scenario</label>
              <select id="o-scn" className="select" value={form.scenario} onChange={(e) => setForm({ ...form, scenario: e.target.value })}>
                {(o?.scenarios ?? [form.scenario]).map((x) => (
                  <option key={x} value={x}>
                    {label(x)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="o-sev">Severity</label>
              <select id="o-sev" className="select" value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}>
                {(o?.severities ?? [form.severity]).map((x) => (
                  <option key={x} value={x}>
                    {label(x)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="o-m">Method</label>
              <select id="o-m" className="select" value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })}>
                {(o?.methods ?? [{ value: 'bo', name: 'Bayesian optimisation' }]).map((m) => (
                  <option key={m.value} value={m.value}>
                    {m.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="o-b">
                Budget: <span className="mono">{form.budget}</span> trials
              </label>
              <input
                id="o-b"
                type="range"
                min={o?.budget.min ?? 5}
                max={o?.budget.max ?? 300}
                value={form.budget}
                onChange={(e) => setForm({ ...form, budget: Number(e.target.value) })}
                style={{ accentColor: 'var(--brand)', height: 36 }}
              />
            </div>
            <div className="span-2 row">
              <button className="btn primary" type="submit" disabled={run.isPending}>
                {run.isPending ? 'Starting…' : 'Run search'}
              </button>
              <ErrorNote error={run.error} />
            </div>
          </form>
        </Card>

        <Card title="Recent searches" pad={false}>
          {optJobs.length ? (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Started</th>
                    <th>Case</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {optJobs.map((j) => (
                    <tr key={j.id} className={`clickable ${j.id === jobId ? 'selected' : ''}`} onClick={() => setJobId(j.id)} tabIndex={0}>
                      <td>{ago(j.created_at)}</td>
                      <td className="mono small">
                        {String(j.params.scenario)} · {String(j.params.severity)} · {String(j.params.method)} · {String(j.params.budget)}
                      </td>
                      <td>
                        <Badge tone={j.status === 'done' ? 'ok' : j.status === 'failed' ? 'danger' : 'info'}>{j.status}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <Empty>No searches yet.</Empty>
          )}
        </Card>
      </div>

      {jobId && <SearchResult id={jobId} />}
      <Recommendations />
    </>
  );
}

function SearchResult({ id }: { id: string }) {
  const { data: job } = useJob<OptimiseResult>(id);
  const done = job?.status === 'done';
  const trials = useTrials(done ? id : null);
  const r = job?.result;

  const chart = useMemo(() => {
    let best = Infinity;
    return (trials.data?.trials ?? []).map((t) => {
      best = Math.min(best, t.score);
      return { trial: t.trial, score: t.score, best, recovered: t.recovered };
    });
  }, [trials.data]);

  if (!job) return <Skeleton h={200} />;
  return (
    <div className="split mt">
      <Card
        title={r ? `${label(r.scenario)} · ${r.severity} · ${r.method_name}` : 'Search'}
        sub={<span className="mono">{id}</span>}
        right={<Badge tone={done ? 'ok' : job.status === 'failed' ? 'danger' : 'info'}>{job.progress?.text ?? job.status}</Badge>}
      >
        {!done && job.progress && (
          <div className="progress" style={{ marginBottom: 12 }}>
            <div style={{ width: `${(job.progress.done / job.progress.total) * 100}%` }} />
          </div>
        )}
        {job.error && <Callout tone="danger">{job.error}</Callout>}
        {done && (
          <>
            <div style={{ height: 240 }} role="img" aria-label="Score per trial, lower is better">
              <ResponsiveContainer>
                <ComposedChart data={chart} margin={{ top: 6, right: 6, left: -12, bottom: 0 }}>
                  <CartesianGrid vertical={false} />
                  <XAxis dataKey="trial" tickLine={false} axisLine={false} />
                  <YAxis tickLine={false} axisLine={false} width={44} />
                  <Tooltip
                    content={({ active, payload }) =>
                      active && payload?.length ? (
                        <div className="chart-tip">
                          Trial {payload[0].payload.trial}: score <strong className="mono">{num(payload[0].payload.score, 3)}</strong>
                          <br />
                          best so far <span className="mono">{num(payload[0].payload.best, 3)}</span>
                        </div>
                      ) : null
                    }
                  />
                  <Scatter dataKey="score" name="Trial score" fill="var(--chart-1)" isAnimationActive={false} />
                  <Line dataKey="best" name="Best so far" stroke="var(--chart-3)" strokeWidth={2} dot={false} type="stepAfter" isAnimationActive={false} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            <div className="legend">
              <span>
                <i style={{ background: 'var(--chart-1)' }} />
                Trial score (lower is better)
              </span>
              <span>
                <i style={{ background: 'var(--chart-3)' }} />
                Best so far
              </span>
            </div>
          </>
        )}
      </Card>

      {r && (
        <Card title="Best settings" sub={`Found at trial ${r.best_trial}`} right={<Provenance kind="simulated" />} pad={false}>
          <div className="table-wrap">
            <table className="table">
              <tbody>
                {KNOBS.map((k) => (
                  <tr key={k}>
                    <td className="mono">{k}</td>
                    <td className="num" style={{ fontWeight: 600 }}>
                      {num(r.best_settings[k], k === 'workers' ? 0 : 3)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Predicted</th>
                  <th className="num">Search</th>
                  <th className="num">Formula</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>Success</td>
                  <td className="num">{pct(r.predicted.success, 1)}</td>
                  <td className="num">{pct(r.formula_predicted.success, 1)}</td>
                </tr>
                <tr>
                  <td>Time to recover</td>
                  <td className="num">{num(r.predicted.mttr_s, 1)} s</td>
                  <td className="num">{num(r.formula_predicted.mttr_s, 1)} s</td>
                </tr>
                <tr>
                  <td>Worst stress after</td>
                  <td className="num">{num(r.predicted.worst_stress_after, 2)}</td>
                  <td className="num">{num(r.formula_predicted.worst_stress_after, 2)}</td>
                </tr>
                <tr>
                  <td>Score (lower is better)</td>
                  <td className="num">{num(r.predicted.score, 3)}</td>
                  <td className="num">{num(r.formula_predicted.score, 3)}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div className="card-foot">{r.all_within_safe_range ? 'All settings stay inside the safe ranges.' : 'Some settings were outside the safe ranges.'}</div>
        </Card>
      )}
    </div>
  );
}

function Recommendations() {
  const recs = useRecommendations();
  return (
    <Card
      title="Recommended settings from the full study"
      sub="18 cases: 6 scenarios × 3 severities, by Member 2's configuration optimiser"
      right={<Provenance kind="simulated" />}
      pad={false}
      className="mt"
    >
      {recs.data ? (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Scenario</th>
                <th>Severity</th>
                {KNOBS.map((k) => (
                  <th key={k} className="num">
                    {k}
                  </th>
                ))}
                <th className="num">Success</th>
                <th className="num">MTTR</th>
                <th>Method</th>
              </tr>
            </thead>
            <tbody>
              {recs.data.recommendations.map((r) => (
                <tr key={r.scenario + r.severity}>
                  <td>{label(r.scenario)}</td>
                  <td>
                    <Badge tone={r.severity === 'high' ? 'warn' : r.severity === 'medium' ? 'info' : 'neutral'}>{r.severity}</Badge>
                  </td>
                  {KNOBS.map((k) => (
                    <td key={k} className="num">
                      {num(r.settings[k], k === 'workers' ? 0 : 2)}
                    </td>
                  ))}
                  <td className="num">{pct(r.pred_success, 1)}</td>
                  <td className="num">{num(r.pred_mttr_s, 1)} s</td>
                  <td className="small">{r.method}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="card-body">
          <Skeleton h={200} />
        </div>
      )}
    </Card>
  );
}
