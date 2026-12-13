import { useState } from 'react';
import { useHistory, useLatest } from '../api/hooks';
import { TimeChart } from '../components/charts';
import { SERIES } from '../lib/series';
import { Card, Empty, ErrorNote, PageHead, Provenance, Segmented } from '../components/ui';
import { num } from '../lib/format';

const WINDOWS = [
  { value: '60', label: '1 min' },
  { value: '300', label: '5 min' },
  { value: '900', label: '15 min' },
  { value: '1800', label: '30 min' },
];

export default function Telemetry() {
  const [win, setWin] = useState('300');
  const history = useHistory(Number(win));
  const latest = useLatest();
  const pts = history.data?.points;
  const t = latest.data?.telemetry;

  const panels = [
    { key: 'cpu', title: 'CPU', now: t && `${num(t.cpu_percent, 1)}%`, max: 100 },
    { key: 'memory', title: 'Memory and swap', now: t && `${num(t.memory_percent, 1)}%`, max: 100 },
    { key: 'disk', title: 'Disk throughput', now: t && `${num(t.disk_read_mbps + t.disk_write_mbps, 1)} MB/s` },
    { key: 'network', title: 'Network throughput', now: t && `${num(t.network_mbps, 2)} MB/s` },
  ];

  return (
    <>
      <PageHead
        title="Live telemetry"
        sub="One reading per second from this machine, collected by the backend sampler that feeds the diagnosis models."
        actions={
          <>
            <Provenance kind="measured" />
            <Segmented label="Time window" value={win} options={WINDOWS} onChange={setWin} />
          </>
        }
      />
      <ErrorNote error={history.error} retry={history.refetch} />
      <div className="grid cols-2">
        {panels.map((p) => (
          <Card
            key={p.key}
            title={p.title}
            sub={`${pts?.length ?? 0} points`}
            right={p.now && <span className="mono" style={{ fontWeight: 600, fontSize: 15 }}>{p.now}</span>}
          >
            <TimeChart points={pts} series={SERIES[p.key]} max={p.max} />
            <div className="legend" style={{ marginTop: 8 }}>
              {SERIES[p.key].map((s) => (
                <span key={s.key}>
                  <i style={{ background: s.color }} />
                  {s.name} ({s.unit})
                </span>
              ))}
            </div>
          </Card>
        ))}
      </div>

      <div className="grid cols-2 mt">
        <Card title="Busiest programs" sub="Refreshed every 5 seconds" pad={false}>
          {latest.data?.top_processes?.length ? (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Program</th>
                    <th className="num">PID</th>
                    <th className="num">CPU %</th>
                    <th className="num">Memory %</th>
                  </tr>
                </thead>
                <tbody>
                  {latest.data.top_processes.map((p) => (
                    <tr key={p.pid}>
                      <td style={{ fontWeight: 500 }}>{p.name}</td>
                      <td className="num">{p.pid}</td>
                      <td className="num">{num(p.cpu_percent, 1)}</td>
                      <td className="num">{num(p.memory_percent, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <Empty>No process list yet.</Empty>
          )}
        </Card>
        <Card title="Current reading" pad={false}>
          {t ? (
            <dl className="kv card-body">
              <dt>CPU</dt>
              <dd className="mono">
                {num(t.cpu_percent, 1)}% of {t.cpu_count} cores · load (1 min) {num(t.load_avg_1m, 2)}
              </dd>
              <dt>Memory</dt>
              <dd className="mono">
                {num(t.memory_percent, 1)}% · {num(t.memory_used_gb, 2)} GB used
              </dd>
              <dt>Swap</dt>
              <dd className="mono">{num(t.swap_percent, 1)}%</dd>
              <dt>Disk</dt>
              <dd className="mono">
                read {num(t.disk_read_mbps, 2)} · write {num(t.disk_write_mbps, 2)} MB/s
              </dd>
              <dt>Network</dt>
              <dd className="mono">
                {num(t.network_mbps, 3)} MB/s · {num(t.network_packets_per_s, 0)} packets/s
              </dd>
              <dt>Processes</dt>
              <dd className="mono">{t.process_count}</dd>
              <dt>Taken at</dt>
              <dd className="mono">{new Date(t.timestamp * 1000).toLocaleTimeString('en-IN')}</dd>
            </dl>
          ) : (
            <Empty>Waiting for the first reading.</Empty>
          )}
        </Card>
      </div>
    </>
  );
}
