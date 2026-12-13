import { useModels } from '../api/hooks';
import { Badge, Bar, Callout, Card, ErrorNote, PageHead, Skeleton, Stat } from '../components/ui';
import { label, num, pct, when } from '../lib/format';

type Any = Record<string, any>;

export default function Models() {
  const { data: m, error, isLoading, refetch } = useModels();
  return (
    <>
      <PageHead
        title="Models & evaluation"
        sub="How the saved models were trained and how well they score on runs and machines they never saw. Reported by the backend from models/meta."
      />
      <ErrorNote error={error} retry={refetch} />
      {isLoading && <Skeleton h={300} />}
      {m && <Body m={m} />}
    </>
  );
}

function Body({ m }: { m: Any }) {
  const rf = m.random_forest?.cv_groupkfold3 ?? {};
  const variants: [string, string, Any][] = [
    ['All features', 'full', rf.full],
    ['Live features', 'live', rf.live],
    ['Live + 20 s history', 'history', rf.history],
  ];
  const auc: [string, string, number | undefined][] = [
    ['Isolation Forest', 'Ujjwal', m.anomaly?.isolation_forest?.roc_auc_vs_stress_proxy],
    ['COPOD', 'Ujjwal', m.anomaly?.copod?.roc_auc_vs_stress_proxy],
    ['GMM', 'Avichal', m.gmm?.roc_auc_vs_stress_proxy],
  ];
  const laptops = Object.entries((m.windows_model?.new_laptop?.accuracy_by_laptop ?? {}) as Record<string, number>);

  return (
    <div className="stack">
      <div className="grid cols-4">
        <Stat label="Training rows" value={Number(m.rows).toLocaleString('en-IN')} hint={`${m.runs} recorded runs`} />
        <Stat label="Workload classes" value={m.labels?.length ?? '—'} hint={(m.labels ?? []).slice(0, 4).map(label).join(', ') + '…'} />
        <Stat label="Live features" value={m.n_features_live} hint={`not measurable live: ${(m.not_live ?? []).length}`} />
        <Stat label="Trained" value={when(m.created_at).split(',')[0]} hint={<span className="mono">md5 {String(m.dataset_md5).slice(0, 10)}…</span>} />
      </div>

      <Callout tone="info" title="Why GroupKFold.">
        Every score below is measured on whole runs the model never saw during training (GroupKFold on run ID), so samples from one run can't leak
        between training and testing.
      </Callout>

      <div className="split">
        <Card title="Workload classifier · Random Forest" sub={m.random_forest?.source}>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Inputs</th>
                  <th className="num">Accuracy</th>
                  <th className="num">Macro F1</th>
                  <th>Per fold</th>
                </tr>
              </thead>
              <tbody>
                {variants.map(([name, key, v]) =>
                  v ? (
                    <tr key={key}>
                      <td>
                        {name} {key === 'history' && <Badge tone="brand">used live</Badge>}
                      </td>
                      <td className="num">
                        {pct(v.accuracy_mean, 1)} <span className="muted">± {pct(v.accuracy_std, 1)}</span>
                      </td>
                      <td className="num">{pct(v.macro_f1_mean, 1)}</td>
                      <td className="mono small">{(v.fold_accuracy ?? []).map((f: number) => pct(f, 0)).join(' · ')}</td>
                    </tr>
                  ) : null,
                )}
              </tbody>
            </table>
          </div>
          <div className="small muted mt">{m.random_forest_history?.inputs}</div>
        </Card>

        <Card title="Windows laptop model" sub="Each laptop scored by a model trained on the others">
          <div className="stack" style={{ gap: 10 }}>
            {laptops.map(([k, v]) => (
              <div className="bar-row" key={k} style={{ gridTemplateColumns: '140px 1fr 56px' }}>
                <span>{label(k)}</span>
                <Bar value={v} color="var(--chart-2)" />
                <span className="mono" style={{ textAlign: 'right' }}>
                  {pct(v, 1)}
                </span>
              </div>
            ))}
          </div>
          <div className="row mt">
            <Badge tone="ok">Mean accuracy {pct(m.windows_model?.new_laptop?.accuracy_mean, 1)}</Badge>
            <Badge tone="info">Macro F1 {pct(m.windows_model?.new_laptop?.macro_f1_mean, 1)}</Badge>
          </div>
        </Card>
      </div>

      <div className="grid cols-2">
        <Card title="Anomaly detectors" sub="ROC-AUC against a stress proxy (0.5 = chance)">
          <div className="stack" style={{ gap: 12 }}>
            {auc.map(([name, who, v]) => (
              <div className="bar-row" key={name} style={{ gridTemplateColumns: '160px 1fr 56px' }}>
                <span>
                  {name} <span className="muted small">· {who}</span>
                </span>
                <Bar value={v ?? 0} threshold={0.5} color="var(--chart-1)" />
                <span className="mono" style={{ textAlign: 'right' }}>
                  {num(v, 3)}
                </span>
              </div>
            ))}
          </div>
          <dl className="kv mt">
            <dt>Alarm model</dt>
            <dd>
              Isolation Forest on {Number(m.isolation_forest_normal?.rows).toLocaleString('en-IN')} normal rows, threshold{' '}
              <span className="mono">{num(m.isolation_forest_normal?.threshold, 4)}</span> (q {m.isolation_forest_normal?.quantile})
            </dd>
            <dt>GMM</dt>
            <dd>
              K = {m.gmm?.k_bic} by BIC, threshold <span className="mono">{num(m.gmm?.threshold, 3)}</span>
            </dd>
          </dl>
        </Card>
        <Card title="Team detectors" sub="Share of the whole dataset each one flags" pad={false}>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Detector</th>
                  <th className="num">Dataset flagged</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries((m.team_detectors ?? {}) as Record<string, Any>).map(([k, v]) => (
                  <tr key={k}>
                    <td>{v.name}</td>
                    <td className="num">{pct(v.dataset_flagged, 2)}</td>
                  </tr>
                ))}
                <tr>
                  <td>Isolation Forest / COPOD (contamination)</td>
                  <td className="num">{pct(m.anomaly?.contamination, 0)}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div className="card-foot mono">
            {Object.entries((m.versions ?? {}) as Record<string, string>)
              .map(([k, v]) => `${k} ${v}`)
              .join(' · ')}
          </div>
        </Card>
      </div>
    </div>
  );
}
