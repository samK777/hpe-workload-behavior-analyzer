/**
 * HTTP client for the FastAPI backend (backend/API.md).
 *
 * Every error from the backend has one shape: { error: { code, message, details } }.
 * When the backend cannot be reached at all, the client switches to demo mode and
 * answers read-only calls from responses recorded from the real backend (src/demo).
 */
import { demoResponse } from './demo';
import type { AskAnswer, Step } from './types';
import { again } from '../lib/problems';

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

/** The real backend just answered, so demo data that nobody asked for can go at once. */
const answered = () => {
  if (demo && !chosen) connection.set(false);
};

/** An error page without our error shape comes from a server in between, not from the backend. */
const codeOf = (status: number) => (status === 502 || status === 503 ? 'unreachable' : status === 504 ? 'gateway' : 'http_error');

const BLIPS = [400, 1200]; // a read that did not get through is tried again after these waits (ms)

/** real: never answer from demo data. For a running fix, where a recorded result would be shown as the person's own. */
export async function call<T>(method: string, path: string, body?: unknown, timeoutMs = 30000, real = false): Promise<T> {
  if (connection.demo && !real) return answerFromDemo<T>(method, path);
  const send = async () => {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const r = await fetch(getApiUrl() + path, {
        method,
        headers: body !== undefined ? { 'Content-Type': 'application/json' } : {},
        body: body !== undefined ? JSON.stringify(body) : undefined,
        signal: ctrl.signal,
      });
      const data = await r.json().catch((e) => {
        if (r.ok) throw e; // cut off half way: not an answer
        return {};
      });
      // GitHub Codespaces stands between the page and the backend: its 502 and 503 mean that nobody answered
      if (!r.ok && !data?.error && codeOf(r.status) === 'unreachable') throw new Error('no answer');
      return { r, data };
    } catch {
      if (ctrl.signal.aborted) throw new ApiError(0, 'timeout', 'The backend is taking too long to answer. Please try again.');
      throw new ApiError(0, 'unreachable', `The backend at ${getApiUrl()} did not answer.`);
    } finally {
      clearTimeout(timer);
    }
  };
  const lost = (e: unknown) => (e as ApiError).code === 'unreachable';
  let answer: Awaited<ReturnType<typeof send>>;
  try {
    answer = await again(send, method === 'GET' ? BLIPS : [], lost);
  } catch (e) {
    // The backend is not running, or the address is wrong: fall back to demo data.
    if (method !== 'GET' || real || !lost(e)) throw e;
    connection.set(true);
    return answerFromDemo<T>(method, path);
  }
  answered();
  const { r, data } = answer;
  if (!r.ok) {
    const e = data?.error ?? {};
    throw new ApiError(r.status, e.code ?? codeOf(r.status), e.message ?? `Request failed (${r.status})`, e.details ?? null);
  }
  return data as T;
}

const SILENT = 100000; // no line for this long (ms): give up. One translation may take 45 s

/** POST /ask/live: calls onStep for every progress line and returns the answer at the end. */
export async function askLive(text: string, onStep: (step: Step) => void): Promise<AskAnswer> {
  const ctrl = new AbortController();
  let timer = setTimeout(() => ctrl.abort(), SILENT);
  const alive = () => {
    clearTimeout(timer);
    timer = setTimeout(() => ctrl.abort(), SILENT);
  };
  const lost = () =>
    ctrl.signal.aborted
      ? new ApiError(0, 'timeout', 'The backend is taking too long to answer. Please try again.')
      : new ApiError(0, 'unreachable', `The backend at ${getApiUrl()} did not answer.`);
  try {
    return await readLive(text, onStep, ctrl.signal, alive, lost);
  } finally {
    clearTimeout(timer);
  }
}

async function readLive(text: string, onStep: (step: Step) => void, signal: AbortSignal, alive: () => void, lost: () => ApiError): Promise<AskAnswer> {
  const r = await fetch(`${getApiUrl()}/ask/live`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
    signal,
  }).catch(() => {
    throw lost();
  });
  if (!r.ok || !r.body) {
    const e = (await r.json().catch(() => ({})))?.error ?? {};
    throw new ApiError(r.status, e.code ?? codeOf(r.status), e.message ?? `Request failed (${r.status})`, e.details ?? null);
  }
  answered();
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let rest = '';
  for (;;) {
    const { done, value } = await reader.read().catch(() => {
      throw lost();
    });
    if (done) throw lost();
    alive();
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
