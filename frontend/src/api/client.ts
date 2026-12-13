/**
 * HTTP client for the FastAPI backend (backend/API.md).
 *
 * Every error from the backend has one shape: { error: { code, message, details } }.
 * When the backend cannot be reached at all, the client switches to demo mode and
 * answers read-only calls from responses recorded from the real backend (src/demo).
 */
import { demoResponse } from './demo';

const STORAGE_KEY = 'wba.apiUrl';
export const DEFAULT_API = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

export function getApiUrl(): string {
  try {
    return localStorage.getItem(STORAGE_KEY) || DEFAULT_API;
  } catch {
    return DEFAULT_API;
  }
}

export function setApiUrl(url: string) {
  try {
    if (url && url !== DEFAULT_API) localStorage.setItem(STORAGE_KEY, url.replace(/\/$/, ''));
    else localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* storage unavailable: keep the default */
  }
}

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;
  constructor(status: number, code: string, message: string, details: unknown = null) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

type Listener = (demo: boolean) => void;
let demo = import.meta.env.VITE_DEMO === 'true';
const listeners = new Set<Listener>();

export const connection = {
  get demo() {
    return demo;
  },
  set(value: boolean) {
    if (value === demo) return;
    demo = value;
    listeners.forEach((l) => l(demo));
  },
  subscribe(l: Listener) {
    listeners.add(l);
    return () => listeners.delete(l);
  },
};

export async function call<T>(method: string, path: string, body?: unknown, timeoutMs = 30000): Promise<T> {
  if (connection.demo) return answerFromDemo<T>(method, path);
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  let r: Response;
  try {
    r = await fetch(getApiUrl() + path, {
      method,
      headers: body !== undefined ? { 'Content-Type': 'application/json' } : {},
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: ctrl.signal,
    });
  } catch {
    clearTimeout(timer);
    // Network failure (backend not running, wrong URL, CORS): fall back to demo data.
    if (method === 'GET') {
      connection.set(true);
      return answerFromDemo<T>(method, path);
    }
    throw new ApiError(0, 'unreachable', `The backend at ${getApiUrl()} did not answer.`);
  }
  clearTimeout(timer);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const e = data?.error ?? {};
    throw new ApiError(r.status, e.code ?? 'http_error', e.message ?? `Request failed (${r.status})`, e.details ?? null);
  }
  return data as T;
}

async function answerFromDemo<T>(method: string, path: string): Promise<T> {
  await new Promise((ok) => setTimeout(ok, 120));
  const res = demoResponse(method, path);
  if (res instanceof ApiError) throw res;
  return res as T;
}

/** Re-try the real backend (used by the "Reconnect" button). */
export async function probeBackend(): Promise<boolean> {
  try {
    const r = await fetch(getApiUrl() + '/health', { signal: AbortSignal.timeout(4000) });
    if (r.ok) {
      connection.set(false);
      return true;
    }
  } catch {
    /* still unreachable */
  }
  return false;
}

export function reportUrl(url: string) {
  return getApiUrl() + url;
}
