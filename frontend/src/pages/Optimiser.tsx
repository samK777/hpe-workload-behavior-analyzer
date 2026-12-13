import { useMemo, useState } from 'react';
import { CartesianGrid, ComposedChart, Line, LineChart, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from 'recharts';
import { useJob, useJobs, useOptimise, useOptions, useRecommendations, useTrials, useTrialsOf } from '../api/hooks';
import type { Job, OptimiseResult, Settings } from '../api/types';
import { Badge, Callout, Card, Empty, ErrorNote, PageHead, Provenance, Skeleton } from '../components/ui';
import { ago, label, num, pct } from '../lib/format';

const KNOBS: (keyof Settings)[] = ['cpu_cap', 'mem_cap', 'io_cap', 'net_cap', 'workers', 'priority'];
const METHODS = [
  { value: 'bo', name: 'Bayesian optimisation' },
  { value: 'ga', name: 'Genetic algorithm' },
  { value: 'random', name: 'Random search' },
];
/** one fixed colour per method, so BO and GA keep their colours on every case */
const METHOD_COLOR: Record<string, string> = { bo: 'var(--chart-1)', ga: 'var(--chart-3)', random: 'var(--chart-4)' };
const colorOf = (method: string) => METHOD_COLOR[method] ?? 'var(--chart-2)';

export default function Optimiser() {
  const options = useOptions();
  const jobs = useJobs();
  const run = useOptimise();
  const [form, setForm] = useState({ scenario: 'cpu_saturation', severity: 'high', method: 'bo', budget: 100 });
  const [picked, setJobId] = useState<string | null>(null);
  const optJobs = (jobs.data?.jobs ?? []).filter((j) => j.kind === 'optimise');
  const jobId = picked ?? optJobs[0]?.id ?? null;
  const selected = optJobs.find((j) => j.id === jobId);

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
      {selected && (
        <MethodComparison
          jobs={optJobs}
          scenario={String(selected.params.scenario)}
          severity={String(selected.params.severity)}
          budget={Number(selected.params.budget)}
          methods={o?.methods ?? METHODS}
        />
      )}
      <Recommendations />
    </>
  );
}

function SearchResult({ id }: { id: string }) {
  const { data: job } = useJob<OptimiseResult>(id);
  const done = job?.status === 'done';
  const running = job?.status === 'running';
  const trials = useTrials(done || running ? id : null, running);
  const r = job?.result;
  const total = r?.budget ?? job?.progress?.total ?? (Number(job?.params.budget) || 'dataMax');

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
        {(done || running) && chart.length > 0 && (
          <>
            <div style={{ height: 240 }} role="img" aria-label="Score per trial, lower is better">
              <ResponsiveContainer>
                <ComposedChart data={chart} margin={{ top: 6, right: 6, left: -12, bottom: 0 }}>
                  <CartesianGrid vertical={false} />
                  {/* the whole budget from the start, so the axis does not stretch while trials arrive */}
                  <XAxis dataKey="trial" type="number" domain={[1, total]} allowDecimals={false} tickLine={false} axisLine={false} />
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

/**
 * BO vs GA (and random search) on one case: the best score so far after each trial, one line per method.
 * Uses the newest finished search of each method for the selected search's scenario and severity.
 */
function MethodComparison({
  jobs,
  scenario,
  severity,
  budget,
  methods,
}: {
  jobs: Job[];
  scenario: string;
  severity: string;
  budget: number;
  methods: { value: string; name: string }[];
}) {
  const run = useOptimise();
  const forCase = jobs.filter((j) => j.params.scenario === scenario && j.params.severity === severity);
  // jobs come newest first, so find() gives the newest search of each method
  const rows = methods.map((m) => ({
    ...m,
    job: (forCase.find((j) => j.params.method === m.value && j.status === 'done') as Job<OptimiseResult> | undefined) ?? null,
    busy: forCase.some((j) => j.params.method === m.value && (j.status === 'queued' || j.status === 'running')),
  }));
  const shown = rows.filter((m) => m.job);
  const missing = rows.filter((m) => !m.job && !m.busy);
  const trials = useTrialsOf(shown.map((m) => m.job!.id));

  const lines = shown.map((m, i) => {
    const list = trials[i]?.data?.trials ?? [];
    let best = Infinity;
    let bestAt = 0;
    const curve = list.map((t) => {
      if (t.score < best) [best, bestAt] = [t.score, t.trial];
      return { trial: t.trial, best };
    });
    return { ...m, curve, best: list.length ? best : null, bestAt, error: trials[i]?.error, loading: trials[i]?.isLoading };
  });
  const chart: Record<string, number>[] = [];
  for (const l of lines) for (const p of l.curve) (chart[p.trial - 1] ??= { trial: p.trial })[l.value] = p.best;
  const scored = lines.filter((l) => l.best !== null);
  const winner = scored.length > 1 ? scored.reduce((a, b) => (b.best! < a.best! ? b : a)).value : null;
  const budgets = new Set(shown.map((m) => m.job!.result?.budget ?? Number(m.job!.params.budget)));

  const runMissing = () =>
    Promise.all(missing.map((m) => run.mutateAsync({ scenario, severity, method: m.value, budget }))).catch(() => {
      /* shown by ErrorNote below */
    });

  return (
    <Card
      title="Compare methods"
      sub={`${label(scenario)} · ${severity}: the best score each method had found after every trial, lower is better`}
      right={<Provenance kind="simulated" />}
      className="mt"
      foot="A trial score is one draw of the simulator, so it can sit below the averaged prediction shown under Best settings."
    >
      {shown.length === 0 ? (
        <Empty>No finished search for this case yet.</Empty>
      ) : (
        <>
          <div style={{ height: 260 }} role="img" aria-label="Best score so far per trial for each optimisation method, lower is better">
            <ResponsiveContainer>
              <LineChart data={chart} margin={{ top: 6, right: 6, left: -12, bottom: 0 }}>
                <CartesianGrid vertical={false} />
                <XAxis dataKey="trial" tickLine={false} axisLine={false} />
                <YAxis tickLine={false} axisLine={false} width={44} />
                <Tooltip
                  content={({ active, payload, label: trial }) =>
                    active && payload?.length ? (
                      <div className="chart-tip">
                        Trial {trial}
                        {payload.map((p) => (
                          <div key={String(p.dataKey)}>
                            {p.name}: <strong className="mono">{num(p.value as number, 3)}</strong>
                          </div>
                        ))}
                      </div>
                    ) : null
                  }
                />
                {lines.map((l) => (
                  <Line
                    key={l.value}
                    dataKey={l.value}
                    name={l.name}
                    stroke={colorOf(l.value)}
                    strokeWidth={2}
                    dot={false}
                    type="stepAfter"
                    isAnimationActive={false}
                  />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
          <div className="legend">
            {lines.map((l) => (
              <span key={l.value}>
                <i style={{ background: colorOf(l.value) }} />
                {l.name}
              </span>
            ))}
          </div>
          {budgets.size > 1 && (
            <Callout tone="warn">These searches had different budgets, so the method with more trials had more chances. Run them with the same budget for a fair comparison.</Callout>
          )}
        </>
      )}

      {shown.length > 0 && (
        <div className="table-wrap mt">
          <table className="table">
            <thead>
              <tr>
                <th>Method</th>
                <th className="num">Trials</th>
                <th className="num">Best trial score</th>
                <th className="num">Found at trial</th>
                <th className="num">Predicted success</th>
                <th>Searched</th>
              </tr>
            </thead>
            <tbody>
              {lines.map((l) => (
                <tr key={l.value}>
                  <td>
                    <span className="row">
                      <i style={{ width: 10, height: 10, borderRadius: 2, background: colorOf(l.value), display: 'inline-block' }} />
                      {l.name}
                      {l.value === winner && <Badge tone="ok">lowest</Badge>}
                    </span>
                  </td>
                  <td className="num">{l.job!.result?.budget ?? String(l.job!.params.budget)}</td>
                  <td className="num">{l.loading ? '…' : l.error ? <span className="muted small">trials not available</span> : num(l.best, 3)}</td>
                  <td className="num">{l.best !== null ? l.bestAt : ''}</td>
                  <td className="num">{pct(l.job!.result?.predicted.success, 1)}</td>
                  <td className="small">{ago(l.job!.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {(missing.length > 0 || rows.some((m) => m.busy)) && (
        <div className="row mt">
          {missing.length > 0 && (
            <button className="btn" type="button" onClick={runMissing} disabled={run.isPending}>
              {run.isPending ? 'Starting…' : `Run ${missing.map((m) => m.name).join(' and ')} with ${budget} trials`}
            </button>
          )}
          {rows
            .filter((m) => m.busy)
            .map((m) => (
              <Badge key={m.value} tone="info">
                {m.name} running…
              </Badge>
            ))}
          <ErrorNote error={run.error} />
        </div>
      )}
    </Card>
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
