import { useMemo, useState } from 'react';
import { Bar as RBar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { X } from 'lucide-react';
import research from '../data/research.json';
import { Badge, Bar, Callout, Card, PageHead, Provenance, Segmented, Stat } from '../components/ui';
import { label, num } from '../lib/format';

type Row = Record<string, any>;
const R = research as unknown as Record<string, any>;
const S = R.summary as Row;

const EVIDENCE_TONE: Record<string, 'warn' | 'danger' | 'neutral'> = {
  'Probable pattern; causal validation required': 'danger',
  'Candidate only; validate temporal/context evidence': 'warn',
  Inconclusive: 'neutral',
};

export default function Research() {
  const [tab, setTab] = useState<'detection' | 'rca' | 'records'>('detection');
  return (
    <>
      <PageHead
        title="V3.3 anomaly study"
        sub="HDBSCAN V3.3 on the shared dataset of 42,923 samples, followed by root-cause analysis of the flagged observations. Results from the committed tables, not recomputed here."
        actions={
          <>
            <Provenance kind="static" />
            <Segmented
              label="Section"
              value={tab}
              onChange={setTab}
              options={[
                { value: 'detection', label: 'Detection' },
                { value: 'rca', label: 'Root cause' },
                { value: 'records', label: 'Flagged records' },
              ]}
            />
          </>
        }
      />
      <Callout tone="warn" title="How to read these results.">
        Flags come from unsupervised score thresholds; the dataset has no ground-truth fault labels, so flag rates are not detection accuracy.
        Root-cause candidates are associations to validate, not confirmed causes.
      </Callout>
      <div className="mt">{tab === 'detection' ? <Detection /> : tab === 'rca' ? <RootCause /> : <Records />}</div>
    </>
  );
}

function Detection() {
  const byWorkload = (R.by_workload as Row[]).map((r) => ({ ...r, name: label(r.workload_type) }));
  const machines = R.by_machine_workload as Row[];
  return (
    <div className="stack">
      <div className="grid cols-5">
        <Stat label="Samples" value={S.dataset_rows.toLocaleString('en-IN')} hint={`${S.model_feature_count} model features`} />
        <Stat label="Flagged (q 0.975)" value={S.final_anomaly_count.toLocaleString('en-IN')} hint={`${num(S.final_anomaly_percent, 2)}%`} tone="warn" />
        <Stat label="High-confidence (q 0.99)" value={S.high_confidence_count} hint={`score ≥ ${num(S.high_confidence_threshold, 3)}`} />
        <Stat label="Clusters" value={S.hdbscan_clusters} hint={`min size ${S.hdbscan_min_cluster_size}, min samples ${S.hdbscan_min_samples}`} />
        <Stat label="PCA" value={`${S.pca_components} comp.`} hint={`${num(S.pca_explained_variance * 100, 1)}% variance kept`} />
      </div>

      <div className="split">
        <Card title="Flag rate by workload type" sub="Share of samples above the primary threshold">
          <div style={{ height: 300 }} role="img" aria-label="Flag rate by workload type">
            <ResponsiveContainer>
              <BarChart data={byWorkload} layout="vertical" margin={{ left: 20, right: 20 }}>
                <CartesianGrid horizontal={false} />
                <XAxis type="number" unit="%" tickLine={false} axisLine={false} />
                <YAxis type="category" dataKey="name" width={130} tickLine={false} axisLine={false} />
                <Tooltip
                  cursor={{ fill: 'var(--neutral-soft)' }}
                  content={({ active, payload }) =>
                    active && payload?.length ? (
                      <div className="chart-tip">
                        <strong>{payload[0].payload.name}</strong>
                        <br />
                        {payload[0].payload.anomalies} of {payload[0].payload.samples} samples ({num(payload[0].payload.anomaly_rate_pct, 2)}%)
                        <br />
                        high-confidence {payload[0].payload.high_confidence}
                      </div>
                    ) : null
                  }
                />
                <RBar dataKey="anomaly_rate_pct" radius={[0, 3, 3, 0]} isAnimationActive={false}>
                  {byWorkload.map((r, i) => (
                    <Cell key={r.name} fill={i === 0 ? 'var(--chart-3)' : 'var(--chart-1)'} />
                  ))}
                </RBar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card title="Threshold choice" pad={false}>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Quantile</th>
                  <th className="num">Score ≥</th>
                  <th className="num">Flagged</th>
                  <th className="num">Share</th>
                </tr>
              </thead>
              <tbody>
                {(R.threshold_comparison as Row[]).map((t) => (
                  <tr key={t.quantile}>
                    <td>
                      {t.quantile} {t.quantile === S.primary_quantile && <Badge tone="brand">primary</Badge>}
                      {t.quantile === S.high_confidence_quantile && <Badge tone="warn">high-confidence</Badge>}
                    </td>
                    <td className="num">{num(t.threshold, 3)}</td>
                    <td className="num">{t.anomaly_count.toLocaleString('en-IN')}</td>
                    <td className="num">{num(t.anomaly_percent, 2)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="card-head" style={{ borderTop: '1px solid var(--border)' }}>
            <h2>Model quality checks</h2>
          </div>
          <div className="card-body stack" style={{ gap: 10 }}>
            {(R.quality_checks as Row[]).map((q) => (
              <div key={q.check} className="row" style={{ flexWrap: 'nowrap', alignItems: 'flex-start' }}>
                <Badge tone={q.status === 'PASS' ? 'ok' : 'danger'}>{q.status}</Badge>
                <div className="small">
                  <strong>{q.check}</strong> <span className="mono">({num(q.value, 2)})</span>
                  <div className="muted">{q.note}</div>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <div className="grid cols-2">
        <Card title="HDBSCAN clusters" sub="Cluster −1 is noise" pad={false}>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Cluster</th>
                  <th className="num">Samples</th>
                  <th className="num">Mean score</th>
                  <th className="num">Flagged</th>
                  <th style={{ width: '28%' }}>Flag rate</th>
                </tr>
              </thead>
              <tbody>
                {(R.clusters as Row[]).map((c) => (
                  <tr key={c.cluster}>
                    <td className="mono">{c.cluster === -1 ? '−1 noise' : c.cluster}</td>
                    <td className="num">{c.count.toLocaleString('en-IN')}</td>
                    <td className="num">{num(c.mean_score, 3)}</td>
                    <td className="num">{c.anomalies}</td>
                    <td>
                      <div className="row" style={{ flexWrap: 'nowrap' }}>
                        <div style={{ flex: 1 }}>
                          <Bar value={c.anomaly_rate_pct} max={100} color={c.cluster === -1 ? 'var(--warn)' : 'var(--chart-1)'} />
                        </div>
                        <span className="mono small">{num(c.anomaly_rate_pct, 1)}%</span>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card title="By host and workload" sub="Flag rate per machine type" pad={false}>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Host</th>
                  <th>Workload</th>
                  <th className="num">Samples</th>
                  <th className="num">Flagged</th>
                  <th className="num">Rate</th>
                </tr>
              </thead>
              <tbody>
                {machines.map((m) => (
                  <tr key={m.machine + m.workload_type}>
                    <td>
                      <Badge tone={m.machine === 'MAC' ? 'info' : 'neutral'}>{m.machine}</Badge>
                    </td>
                    <td>{label(m.workload_type)}</td>
                    <td className="num">{m.samples.toLocaleString('en-IN')}</td>
                    <td className="num">{m.anomalies}</td>
                    <td className="num" style={{ color: m.anomaly_rate_pct > 5 ? 'var(--warn)' : undefined }}>
                      {num(m.anomaly_rate_pct, 2)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </div>
  );
}

function RootCause() {
  const total = (R.candidate_mix as Row[]).reduce((a, b) => a + b.count, 0);
  const colors = ['var(--border-strong)', '#7c2d12', 'var(--chart-3)', '#d97706', 'var(--chart-1)', '#60a5fa', 'var(--chart-2)'];
  return (
    <div className="stack">
      <div className="grid cols-3">
        {(R.evidence_mix as Row[]).map((e) => (
          <Stat key={e.evidence} label={e.evidence} value={e.count} hint={`${num((e.count / total) * 100, 1)}% of ${total.toLocaleString('en-IN')} flagged`} />
        ))}
      </div>
      <div className="grid cols-2">
        <Card title="Provisional cause candidates" sub={`${total.toLocaleString('en-IN')} flagged observations`} right={<Provenance kind="candidate" />}>
          <div style={{ display: 'flex', height: 14, borderRadius: 4, overflow: 'hidden', gap: 2 }} aria-hidden>
            {(R.candidate_mix as Row[]).map((c, i) => (
              <div key={c.candidate} style={{ flex: c.count, background: colors[i % colors.length] }} />
            ))}
          </div>
          <div className="stack mt" style={{ gap: 8 }}>
            {(R.candidate_mix as Row[]).map((c, i) => (
              <div key={c.candidate} className="row" style={{ flexWrap: 'nowrap' }}>
                <span style={{ width: 10, height: 10, borderRadius: 2, background: colors[i % colors.length], flex: 'none' }} />
                <span style={{ flex: 1 }}>{c.candidate}</span>
                <span className="mono">{c.count}</span>
              </div>
            ))}
          </div>
        </Card>
        <Card title="Which resource families deviate" sub="Share of feature deviations of 3 or more, across flagged observations">
          <div className="stack" style={{ gap: 12 }}>
            {(R.family_attribution as Row[]).map((f) => (
              <div className="bar-row" key={f.feature_family} style={{ gridTemplateColumns: '90px 1fr 56px' }}>
                <span>{f.feature_family}</span>
                <Bar value={f.pct_feature_deviations_ge_3} max={35} color="var(--chart-1)" />
                <span className="mono" style={{ textAlign: 'right' }}>
                  {num(f.pct_feature_deviations_ge_3, 1)}%
                </span>
              </div>
            ))}
          </div>
          <div className="small muted mt">{R.caveat}</div>
        </Card>
      </div>
      <Card title="Anomaly episodes" sub="Consecutive flagged samples grouped into events, strongest first" pad={false}>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Event</th>
                <th>Workload</th>
                <th>Start</th>
                <th className="num">Samples · span</th>
                <th className="num">Peak score</th>
                <th className="num">CPU % before → during</th>
                <th className="num">Memory % before → during</th>
                <th>Top candidate</th>
              </tr>
            </thead>
            <tbody>
              {(R.episodes as Row[]).slice(0, 25).map((e) => (
                <tr key={e.event_id}>
                  <td className="mono">#{e.event_id}</td>
                  <td>
                    {e.workload_id}
                    <div className="small muted">
                      {e.machine} · {e.intensity}
                    </div>
                  </td>
                  <td className="mono small">{String(e.start_timestamp).replace('T', ' ').slice(5, 19)}</td>
                  <td className="num">
                    {e.anomalous_samples} · {num(e.span_seconds, 1)} s
                  </td>
                  <td className="num">{num(e.max_anomaly_score, 3)}</td>
                  <td className="num">
                    {num(e.cpu_percent_before_median, 1)} → {num(e.cpu_percent_during_median, 1)}
                  </td>
                  <td className="num">
                    {num(e.memory_percent_before_median, 1)} → {num(e.memory_percent_during_median, 1)}
                  </td>
                  <td className="small">{e.top_rca_candidate}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function Records() {
  const rows = R.high_confidence as Row[];
  const types = ['all', ...Array.from(new Set(rows.map((r) => r.workload_type as string)))];
  const [type, setType] = useState('all');
  const [host, setHost] = useState('all');
  const [open, setOpen] = useState<Row | null>(null);
  const shown = rows.filter((r) => (type === 'all' || r.workload_type === type) && (host === 'all' || r.machine === host));
  const feats = useMemo(() => (open ? (R.features as Row[]).filter((f) => f.row_index === open.row_index).sort((a, b) => a.feature_rank - b.feature_rank) : []), [open]);

  return (
    <>
      <Card
        title="High-confidence flagged records"
        sub={`Top ${rows.length} by score · showing ${shown.length}`}
        right={
          <>
            <select className="select" aria-label="Workload type" value={type} onChange={(e) => setType(e.target.value)}>
              {types.map((t) => (
                <option key={t} value={t}>
                  {t === 'all' ? 'All workloads' : label(t)}
                </option>
              ))}
            </select>
            <select className="select" aria-label="Host" value={host} onChange={(e) => setHost(e.target.value)}>
              <option value="all">All hosts</option>
              <option value="MAC">MAC</option>
              <option value="WIN">WIN</option>
            </select>
          </>
        }
        pad={false}
      >
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Workload</th>
                <th>Host</th>
                <th>Timestamp</th>
                <th className="num">Score</th>
                <th>Provisional candidate</th>
                <th>Evidence</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.row_index} className="clickable" onClick={() => setOpen(r)} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && setOpen(r)}>
                  <td>
                    <div style={{ fontWeight: 500 }}>{r.workload_id}</div>
                    <div className="small muted mono">row {r.row_index}</div>
                  </td>
                  <td>
                    <Badge tone={r.machine === 'MAC' ? 'info' : 'neutral'}>{r.machine}</Badge>
                  </td>
                  <td className="mono small">{String(r.timestamp).replace('T', ' ')}</td>
                  <td className="num" style={{ color: 'var(--warn)', fontWeight: 600 }}>
                    {num(r.anomaly_score, 3)}
                  </td>
                  <td className="small" style={{ maxWidth: 320 }}>
                    {r.provisional_rca_candidate}
                  </td>
                  <td>
                    <Badge tone={EVIDENCE_TONE[r.evidence_confidence] ?? 'neutral'}>{String(r.evidence_confidence).split(';')[0]}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      {open && (
        <>
          <div className="drawer-backdrop" onClick={() => setOpen(null)} />
          <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="rec-title">
            <div className="card-head">
              <div>
                <h2 id="rec-title">{open.workload_id}</h2>
                <div className="sub mono">{open.run_id}</div>
              </div>
              <div className="right">
                <button className="btn icon ghost" aria-label="Close" onClick={() => setOpen(null)}>
                  <X size={18} />
                </button>
              </div>
            </div>
            <div className="drawer-body stack">
              <dl className="kv">
                <dt>Timestamp</dt>
                <dd className="mono">{open.timestamp}</dd>
                <dt>Anomaly score</dt>
                <dd className="mono">{num(open.anomaly_score, 4)}</dd>
                <dt>Cluster</dt>
                <dd className="mono">{feats[0]?.hdbscan_cluster === -1 ? '−1 (noise)' : feats[0]?.hdbscan_cluster ?? '—'}</dd>
                <dt>Baseline</dt>
                <dd>
                  {feats[0]?.baseline_level ?? '—'} (n = {feats[0]?.baseline_n ?? '—'})
                </dd>
              </dl>
              <Callout tone="warn" title={open.provisional_rca_candidate}>
                {open.evidence_confidence}
              </Callout>
              <Card title="Top deviating features" pad={false}>
                <table className="table">
                  <thead>
                    <tr>
                      <th>Feature</th>
                      <th className="num">Observed</th>
                      <th className="num">Baseline</th>
                      <th className="num">Deviation</th>
                    </tr>
                  </thead>
                  <tbody>
                    {feats.map((f) => (
                      <tr key={f.feature}>
                        <td>
                          <div className="mono small">{f.feature}</div>
                          <div className="small muted">{f.feature_family}</div>
                        </td>
                        <td className="num">{num(f.raw_value, 3)}</td>
                        <td className="num">{num(f.baseline_median, 3)}</td>
                        <td className="num" style={{ color: Math.abs(f.signed_robust_deviation) >= 3 ? 'var(--warn)' : undefined, fontWeight: 600 }}>
                          {f.signed_robust_deviation > 0 ? '+' : ''}
                          {num(f.signed_robust_deviation, 2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
              <div className="small muted">{R.caveat}</div>
            </div>
          </aside>
        </>
      )}
    </>
  );
}
