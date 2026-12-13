/** Small helpers that turn backend values into text. Missing values show as a dash. */
const DASH = '—';

export function num(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(Number(value))) return DASH;
  return Number(value).toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** 0.567 -> "57%" */
export function pct(value: number | null | undefined, digits = 0): string {
  return value == null || !Number.isFinite(Number(value)) ? DASH : `${num(Number(value) * 100, digits)}%`;
}

export function cap(text: string | null | undefined): string {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : '';
}

const WORDS: Record<string, string> = { cpu: 'CPU', gpu: 'GPU', io: 'I/O', gmm: 'GMM', hdbscan: 'HDBSCAN', copod: 'COPOD', pca: 'PCA' };

/** "cpu_saturation" -> "CPU saturation" */
export function label(value: string | null | undefined): string {
  if (!value) return DASH;
  return cap(
    value
      .split('_')
      .map((w) => WORDS[w.toLowerCase()] ?? w)
      .join(' '),
  );
}

/** The backend's times are UTC; one without a zone would otherwise be read as local time. */
function utc(iso: string): Date {
  return new Date(/(Z|[+-]\d\d:?\d\d)$/.test(iso) ? iso : `${iso}Z`);
}

export function when(iso: string | null | undefined): string {
  if (!iso) return DASH;
  const d = utc(iso);
  return Number.isNaN(d.getTime())
    ? DASH
    : d.toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export function ago(iso: string | null | undefined): string {
  if (!iso) return DASH;
  const s = Math.round((Date.now() - utc(iso).getTime()) / 1000);
  if (Number.isNaN(s)) return DASH;
  if (s < 10) return 'just now';
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  const days = Math.round(s / 86400);
  return `${days} day${days === 1 ? '' : 's'} ago`;
}

/** Chart times come from the machine's own clock, so they are shown as they are. */
export function shortTime(value: string): string {
  return /T?(\d\d:\d\d:\d\d)/.exec(value)?.[1] ?? value;
}

export function stressColor(value: number, threshold = 0.3): string {
  if (value >= 0.7) return 'var(--danger)';
  return value >= threshold ? 'var(--warn)' : 'var(--ok)';
}
