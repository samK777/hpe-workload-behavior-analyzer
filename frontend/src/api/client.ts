/**
 * HTTP client for the FastAPI backend (backend/API.md).
 *
 * Every error from the backend has one shape: { error: { code, message, details } }.
 * When the backend cannot be reached at all, the client switches to demo mode and
 * answers read-only calls from responses recorded from the real backend (src/demo).
 */
import { demoResponse } from './demo';
import type { AskAnswer, Step } from './types';

const STORAGE_KEY = 'wba.apiUrl';
/** The backend serves the built console itself, so the page's own address is the backend. Only `npm run dev` has two addresses. */
const OWN = !import.meta.env.DEV && location.protocol.startsWith('http') && import.meta.env.VITE_DEMO !== 'true';
export const DEFAULT_API: string = import.meta.env.VITE_API_URL || (OWN ? location.origin : 'http://localhost:8000');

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
let chosen = demo; // demo data was asked for, so do not leave it without being told to
const listeners = new Set<Listener>();

export const connection = {
  get demo() {
    return demo;
  },
  set(value: boolean, byPerson = false) {
    chosen = value && byPerson;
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
    if (ctrl.signal.aborted) throw new ApiError(0, 'timeout', 'The backend is taking too long to answer. Please try again.');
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

/** POST /ask/live: calls onStep for every progress line and returns the answer at the end. */
export async function askLive(text: string, onStep: (step: Step) => void): Promise<AskAnswer> {
  const lost = new ApiError(0, 'unreachable', `The backend at ${getApiUrl()} did not answer.`);
  const r = await fetch(`${getApiUrl()}/ask/live`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  }).catch(() => {
    throw lost;
  });
  if (!r.ok || !r.body) {
    const e = (await r.json().catch(() => ({})))?.error ?? {};
    throw new ApiError(r.status, e.code ?? 'http_error', e.message ?? `Request failed (${r.status})`, e.details ?? null);
  }
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let rest = '';
  for (;;) {
    const { done, value } = await reader.read().catch(() => {
      throw lost;
    });
    if (done) throw lost;
    const lines = (rest + decoder.decode(value, { stream: true })).split('\n');
    rest = lines.pop() ?? '';
    for (const line of lines) {
      const x = JSON.parse(line);
      if (x.step) onStep(x.step);
      else if (x.answer) return x.answer;
      else throw new ApiError(500, x.error.code, x.error.message, x.error.details);
    }
  }
}

async function answerFromDemo<T>(method: string, path: string): Promise<T> {
  await new Promise((ok) => setTimeout(ok, 120));
  const res = demoResponse(method, path);
  if (res instanceof ApiError) throw res;
  return res as T;
}

/** Demo data that nobody asked for must not stay on screen: look for the real backend every 5 seconds. */
setInterval(() => {
  if (demo && !chosen) void probeBackend();
}, 5000);

/** Re-try the real backend (used by the "Connect" button and the check above). */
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
