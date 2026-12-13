import { Link } from 'react-router-dom';
import { CheckCircle2, Siren } from 'lucide-react';
import { useDiagnosis } from '../api/hooks';
import type { DetectorResult } from '../api/types';
import { StressGauges } from '../components/charts';
import { Badge, Bar, Callout, Card, Empty, ErrorNote, PageHead, Provenance, Skeleton } from '../components/ui';
import { cap, label, num, pct } from '../lib/format';

const DETECTOR_OWNER: Record<string, string> = {
  isolation_forest: 'Isolation Forest, normal rows · Ujjwal',
  isolation_forest_all_rows: 'Isolation Forest, all rows · Ujjwal',
  copod: 'COPOD · Ujjwal',
  gmm: 'GMM · Avichal',
  kmeans_distance: 'K-Means distance · Arshita',
  cluster_size: 'Cluster size · Eshita',
  hdbscan: 'HDBSCAN V3.3 · Ashish',
};

export default function Diagnosis() {
  const { data: d, error, isLoading, refetch } = useDiagnosis();
  const detectors = d
    ? (Object.entries(d.anomaly).filter(([, v]) => typeof v === 'object') as [string, DetectorResult][])
    : [];
  const probs = d ? Object.entries(d.probabilities).sort((a, b) => b[1] - a[1]) : [];

  return (
    <>
      <PageHead
        title="Diagnosis & root cause"
        sub="Is something wrong, what kind of workload is it, and which signals stand out. Refreshed every 5 seconds."
        actions={
          <>
            <Provenance kind="measured" />
            <Provenance kind="candidate" />
          </>
        }
      />
      <ErrorNote error={error} retry={refetch} />
      {isLoading && <Skeleton h={300} />}
      {d && (
        <div className="stack">
          <div
            className="card"
            style={{
              padding: '18px 20px',
              display: 'flex',
              gap: 14,
              alignItems: 'center',
              background: d.problem ? 'var(--warn-soft)' : undefined,
            }}
          >
            {d.problem ? <Siren size={26} color="var(--warn)" aria-hidden /> : <CheckCircle2 size={26} color="var(--ok)" aria-hidden />}
            <div style={{ flex: 1 }}>
              <div style={{ fontSize: 18, fontWeight: 600 }}>{d.summary}</div>
              <div className="small muted">
                Alarm held for {d.alarming_seconds} seconds
                {d.alarm_raised_by.length > 0 && <> · raised by {d.alarm_raised_by.join(', ')}</>}
                {d.scenario && (
                  <>
                    {' '}
                    · matches optimiser scenario <span className="mono">{d.scenario}</span>
                  </>
                )}
              </div>
            </div>
            {d.problem && (
              <Link to="/remediation" className="btn primary">
                Plan a fix
              </Link>
            )}
          </div>

          <StressGauges stress={d.stress} />

          <div className="split">
            <Card
              title="Root-cause signals"
              sub={d.root_cause ? `Compared with ${d.root_cause.compared_with}` : undefined}
              right={<Provenance kind="candidate" />}
              pad={false}
            >
              {d.root_cause ? (
                <>
                  <div className="card-body" style={{ paddingBottom: 6 }}>
                    <div style={{ fontSize: 16, fontWeight: 600 }}>{cap(d.root_cause.text)}</div>
                    {d.root_cause.resource && <div className="small muted">Main resource: {d.root_cause.resource}</div>}
                  </div>
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Signal</th>
                          <th className="num">Now</th>
                          <th className="num">Usual</th>
                          <th style={{ width: '30%' }}>Deviation</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.root_cause.signals.map((s) => (
                          <tr key={s.metric}>
                            <td>
                              <div style={{ fontWeight: 500 }}>{s.name}</div>
                              <div className="small muted">{s.resource}</div>
                            </td>
                            <td className="num">
                              {num(s.value, 2)} {s.unit}
                            </td>
                            <td className="num">
                              {num(s.usual, 2)} {s.unit}
                            </td>
                            <td>
                              <div className="row" style={{ flexWrap: 'nowrap' }}>
                                <div style={{ flex: 1 }}>
                                  <Bar value={Math.abs(s.deviation)} max={8} threshold={3} color={Math.abs(s.deviation) >= 3 ? 'var(--warn)' : 'var(--chart-1)'} />
                                </div>
                                <span className="mono small" style={{ width: 44, textAlign: 'right' }}>
                                  {s.deviation > 0 ? '+' : ''}
                                  {num(s.deviation, 1)}
                                </span>
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="card-foot">
                    {cap(d.root_cause.note)}. The line on each bar marks a deviation of 3.
                  </div>
                </>
              ) : (
                <Empty>No root cause to show: nothing looks wrong right now.</Empty>
              )}
            </Card>

            <div className="stack">
              <Card title="Workload classification" sub={d.models.classifier}>
                <div className="row between" style={{ marginBottom: 12 }}>
                  <span style={{ fontWeight: 600, fontSize: 16 }}>{label(d.workload_type)}</span>
                  <Badge tone="info">{pct(d.confidence)} confidence</Badge>
                </div>
                <div className="stack" style={{ gap: 8 }}>
                  {probs.map(([k, v]) => (
                    <div className="bar-row" key={k} style={{ gridTemplateColumns: '130px 1fr 48px' }}>
                      <span>{label(k)}</span>
                      <Bar value={v} color={k === d.workload_type ? 'var(--brand)' : 'var(--border-strong)'} />
                      <span className="mono" style={{ textAlign: 'right' }}>
                        {pct(v)}
                      </span>
                    </div>
                  ))}
                </div>
                {d.classifier_said && (
                  <div className="small muted mt">
                    Last 5 s model said <strong>{label(d.classifier_said.last_5s)}</strong>, 20 s history model said{' '}
                    <strong>{label(d.classifier_said.last_20s)}</strong>. Bars show the 5 s model.
                  </div>
                )}
                <div className="small muted" style={{ marginTop: 6 }}>
                  Cross-validated on runs it never saw (GroupKFold): accuracy {pct(d.models.classifier_cv_accuracy, 1)}, macro F1{' '}
                  {pct(d.models.classifier_cv_macro_f1, 1)}.
                </div>
              </Card>

              {d.root_cause?.busiest_programs && d.root_cause.busiest_programs.length > 0 && (
                <Card title="Busiest programs at the time" pad={false}>
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Program</th>
                          <th className="num">PID</th>
                          <th className="num">CPU %</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.root_cause.busiest_programs.map((p) => (
                          <tr key={p.pid}>
                            <td>{p.name}</td>
                            <td className="num">{p.pid}</td>
                            <td className="num">{num(p.cpu_percent, 1)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Card>
              )}
            </div>
          </div>

          <Card title="Detector ensemble" sub="Every team member's detector scores the same live reading" pad={false}>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Detector · owner</th>
                    <th>Role</th>
                    <th className="num">Score</th>
                    <th className="num">Threshold</th>
                    <th>Flag</th>
                  </tr>
                </thead>
                <tbody>
                  {detectors.map(([k, v]) => (
                    <tr key={k}>
                      <td style={{ fontWeight: 500 }}>{DETECTOR_OWNER[k] ?? label(k)}</td>
                      <td>{k === 'isolation_forest' ? <Badge tone="brand">Can raise the alarm</Badge> : <span className="muted">Compared only</span>}</td>
                      <td className="num">{num(v.score, 3)}</td>
                      <td className="num">{v.threshold != null ? num(v.threshold, 3) : '—'}</td>
                      <td>{v.flag ? <Badge tone="warn">Flagged</Badge> : <Badge tone="ok">Normal</Badge>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="card-foot">{cap(String(d.anomaly.note ?? ''))}</div>
          </Card>

          {d.not_detectable_here.length > 0 && (
            <Callout tone="info" title="Not detectable on this machine:">
              {d.not_detectable_here.join(', ')}
            </Callout>
          )}
        </div>
      )}
    </>
  );
}
