import type { ReactNode } from 'react';
import clsx from 'clsx';
import { AlertTriangle, CircleAlert, Inbox, Info } from 'lucide-react';
import type { ApiError } from '../api/client';
import { canRetry, explain } from '../lib/problems';

export function PageHead({ title, sub, actions }: { title: string; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}

export function Card({
  title,
  sub,
  right,
  children,
  foot,
  className,
  pad = true,
}: {
  title?: ReactNode;
  sub?: ReactNode;
  right?: ReactNode;
  children?: ReactNode;
  foot?: ReactNode;
  className?: string;
  pad?: boolean;
}) {
  return (
    <section className={clsx('card', className)}>
      {(title || right) && (
        <div className="card-head">
          <div>
            {title && <h2>{title}</h2>}
            {sub && <div className="sub">{sub}</div>}
          </div>
          {right && <div className="right">{right}</div>}
        </div>
      )}
      {pad ? <div className="card-body">{children}</div> : children}
      {foot && <div className="card-foot">{foot}</div>}
    </section>
  );
}

export function Stat({ label, value, hint, tone }: { label: ReactNode; value: ReactNode; hint?: ReactNode; tone?: 'warn' | 'ok' | 'danger' }) {
  const color = tone === 'warn' ? 'var(--warn)' : tone === 'ok' ? 'var(--ok)' : tone === 'danger' ? 'var(--danger)' : undefined;
  return (
    <div className="card stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value" style={{ color }}>
        {value}
      </div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}

type Tone = 'neutral' | 'info' | 'ok' | 'warn' | 'danger' | 'brand';
export function Badge({ tone = 'neutral', children, dot, title }: { tone?: Tone; children: ReactNode; dot?: boolean; title?: string }) {
  return (
    <span className={clsx('badge', tone)} title={title}>
      {dot && <span className="dot" />}
      {children}
    </span>
  );
}

/** Says where a number came from: a real reading, the optimiser's simulator, or a static research table. */
export function Provenance({ kind }: { kind: 'measured' | 'simulated' | 'candidate' | 'static' }) {
  const map = {
    measured: { tone: 'info' as Tone, text: 'Measured', title: 'A real reading from this machine' },
    simulated: { tone: 'neutral' as Tone, text: 'Simulated', title: "A prediction of the optimiser's simulator, not a measurement" },
    candidate: { tone: 'warn' as Tone, text: 'Lead, not proof', title: 'A diagnostic association to validate, not a confirmed cause' },
    static: { tone: 'brand' as Tone, text: 'V3.3 results', title: 'From the committed V3.3 result tables' },
  }[kind];
  return (
    <Badge tone={map.tone} title={map.title}>
      {map.text}
    </Badge>
  );
}

export function Callout({ tone = 'info', children, title }: { tone?: 'info' | 'warn' | 'danger' | 'ok'; children: ReactNode; title?: ReactNode }) {
  const Icon = tone === 'info' ? Info : tone === 'ok' ? Info : tone === 'warn' ? AlertTriangle : CircleAlert;
  return (
    <div className={clsx('callout', tone)} role={tone === 'danger' ? 'alert' : 'note'}>
      <Icon size={18} aria-hidden />
      <div>
        {title && <strong>{title} </strong>}
        {children}
      </div>
    </div>
  );
}

export function Empty({ children, icon }: { children: ReactNode; icon?: ReactNode }) {
  return (
    <div className="empty">
      {icon ?? <Inbox size={28} aria-hidden />}
      <div>{children}</div>
    </div>
  );
}

/** What went wrong in plain words. `retry` adds a button when trying again can help. */
export function ErrorNote({ error, retry }: { error: unknown; retry?: () => unknown }) {
  if (!error) return null;
  return (
    <Callout tone={(error as ApiError).code === 'collecting' ? 'info' : 'warn'}>
      {explain(error)}
      {retry && canRetry(error) && (
        <div style={{ marginTop: 8 }}>
          <button className="btn sm" onClick={() => void retry()}>
            Try again
          </button>
        </div>
      )}
    </Callout>
  );
}

export function Skeleton({ h = 16, w = '100%' }: { h?: number; w?: number | string }) {
  return <div className="skeleton" style={{ height: h, width: w }} />;
}

export function Bar({ value, max = 1, color = 'var(--brand)', threshold }: { value: number; max?: number; color?: string; threshold?: number }) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  return (
    <div className="bar-track">
      <div className="bar-fill" style={{ width: `${pct}%`, background: color }} />
      {threshold !== undefined && <div className="threshold-line" style={{ left: `${(threshold / max) * 100}%` }} />}
    </div>
  );
}

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
  disabled,
}: {
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)} disabled={disabled}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
