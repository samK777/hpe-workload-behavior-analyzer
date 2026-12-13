import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Cpu, HardDrive, MemoryStick, Network } from 'lucide-react';
import type { HistoryPoint, Resource, Stress } from '../api/types';
import { shortTime, stressColor } from '../lib/format';
import type { Series } from '../lib/series';
import { Skeleton } from './ui';

export function TimeChart({ points, series, height = 220, max }: { points?: HistoryPoint[]; series: Series[]; height?: number; max?: number }) {
  if (!points) return <Skeleton h={height} />;
  const unit = series[0]?.unit ?? '';
  return (
    <div style={{ height }} role="img" aria-label={`${series.map((s) => s.name).join(' and ')} over time`}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={points} margin={{ top: 6, right: 6, bottom: 0, left: -12 }}>
          <defs>
            {series.map((s) => (
              <linearGradient key={s.key} id={`g-${s.key}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={s.color} stopOpacity={0.22} />
                <stop offset="100%" stopColor={s.color} stopOpacity={0} />
              </linearGradient>
            ))}
          </defs>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="timestamp" tickFormatter={shortTime} minTickGap={48} tickLine={false} axisLine={false} />
          <YAxis domain={[0, max ?? 'auto']} tickLine={false} axisLine={false} width={44} />
          <Tooltip
            content={({ active, payload, label }) =>
              active && payload?.length ? (
                <div className="chart-tip">
                  <div className="mono muted">{shortTime(String(label))}</div>
                  {payload.map((p) => (
                    <div key={String(p.dataKey)}>
                      <span style={{ color: p.color }}>●</span> {p.name}:{' '}
                      <strong className="mono">
                        {Number(p.value).toFixed(2)} {unit}
                      </strong>
                    </div>
                  ))}
                </div>
              ) : null
            }
          />
          {series.map((s) => (
            <Area
              key={s.key}
              type="monotone"
              dataKey={s.key}
              name={s.name}
              stroke={s.color}
              strokeWidth={2}
              fill={`url(#g-${s.key})`}
              isAnimationActive={false}
              dot={false}
            />
          ))}
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

const ICONS = { cpu: Cpu, memory: MemoryStick, disk: HardDrive, network: Network };
const NAMES = { cpu: 'CPU', memory: 'Memory', disk: 'Disk', network: 'Network' };

export function StressGauges({ stress, threshold = 0.3, detail }: { stress?: Stress; threshold?: number; detail?: Partial<Record<Resource, string>> }) {
  return (
    <div className="grid cols-4">
      {(['cpu', 'memory', 'disk', 'network'] as Resource[]).map((r) => {
        const Icon = ICONS[r];
        const v = stress?.[r];
        const over = v != null && v >= threshold;
        return (
          <div className="card gauge" key={r}>
            <div className="gauge-top">
              <span className="gauge-name">
                <Icon size={16} aria-hidden style={{ color: 'var(--text-3)' }} />
                {NAMES[r]}
              </span>
              {over && <span className="badge warn">Above {threshold}</span>}
            </div>
            {v == null ? (
              <Skeleton h={30} w={80} />
            ) : (
              <div className="gauge-value" style={{ color: over ? 'var(--warn)' : undefined }}>
                {v.toFixed(2)}
              </div>
            )}
            <div className="gauge-track" aria-hidden>
              <div className="gauge-fill" style={{ width: `${(v ?? 0) * 100}%`, background: stressColor(v ?? 0, threshold) }} />
              <div className="threshold-line" style={{ left: `${threshold * 100}%` }} />
            </div>
            <div className="small muted">{detail?.[r] ?? 'Stress, 0 healthy to 1 worst in dataset'}</div>
          </div>
        );
      })}
    </div>
  );
}
