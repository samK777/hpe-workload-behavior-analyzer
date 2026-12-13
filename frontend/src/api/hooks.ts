import { useEffect, useState } from 'react';
import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { call, connection } from './client';
import type {
  AskStatus,
  CheckedPlan,
  Diagnosis,
  Fix,
  FixMode,
  FixStatus,
  Health,
  HistoryPoint,
  Incident,
  Job,
  Options,
  Overview,
  Program,
  Recommendation,
  Report,
  Stress,
  Telemetry,
  Trial,
  Watch,
  Workload,
} from './types';

const get = <T,>(path: string) => () => call<T>('GET', path);

export const useHealth = () => useQuery({ queryKey: ['health'], queryFn: get<Health>('/health'), refetchInterval: 15000 });
export const useOptions = () => useQuery({ queryKey: ['options'], queryFn: get<Options>('/options'), staleTime: Infinity });
export const useOverview = () =>
  useQuery({ queryKey: ['overview'], queryFn: get<Overview>('/overview'), refetchInterval: 5000 });
export const useHistory = (seconds = 300) =>
  useQuery({
    queryKey: ['history', seconds],
    queryFn: get<{ points: HistoryPoint[]; every_s: number }>(`/telemetry/history?seconds=${seconds}`),
    refetchInterval: 2000,
  });
export const useLatest = () =>
  useQuery({
    queryKey: ['latest'],
    queryFn: get<{ telemetry: Telemetry; stress: Stress; top_processes?: Program[] }>('/telemetry/latest?processes=true'),
    refetchInterval: 5000,
  });
export const useDiagnosis = () =>
  useQuery({ queryKey: ['diagnose'], queryFn: get<Diagnosis & { stress: Stress }>('/diagnose'), refetchInterval: 5000, retry: 1 });
export const useModels = () => useQuery({ queryKey: ['models'], queryFn: get<Record<string, any>>('/models'), staleTime: 60000 });
export const useReports = () => useQuery({ queryKey: ['reports'], queryFn: get<{ reports: Report[] }>('/reports') });
export const useIncidents = () =>
  useQuery({ queryKey: ['incidents'], queryFn: get<{ incidents: Incident[] }>('/incidents?limit=100'), refetchInterval: 10000 });
export const useIncident = (id: string | null) =>
  useQuery({ queryKey: ['incident', id], queryFn: get<Incident>(`/incidents/${id}`), enabled: !!id });
export const useWatch = () => useQuery({ queryKey: ['watch'], queryFn: get<Watch>('/watch'), refetchInterval: 5000 });
export const useFixStatus = () => useQuery({ queryKey: ['fix-status'], queryFn: get<FixStatus>('/fix/status'), refetchInterval: 15000 });
export const useFixes = () => useQuery({ queryKey: ['fixes'], queryFn: get<{ fixes: Fix[] }>('/fixes?limit=100'), refetchInterval: 5000 });
export const useWorkloads = () =>
  useQuery({ queryKey: ['workloads'], queryFn: get<{ workloads: Workload[] }>('/workloads'), refetchInterval: 8000, retry: 0 });
export const useRecommendations = () =>
  useQuery({ queryKey: ['recommendations'], queryFn: get<{ recommendations: Recommendation[] }>('/recommendations'), staleTime: Infinity });
export const useChecked = (scenario: string, severity: string) =>
  useQuery({
    queryKey: ['checked', scenario, severity],
    queryFn: get<CheckedPlan>(`/recommendations/checked?scenario=${scenario}&severity=${severity}`),
    enabled: !!scenario && !!severity,
    retry: 0,
  });
export const useJobs = () =>
  useQuery({
    queryKey: ['jobs'],
    queryFn: get<{ jobs: Job[] }>('/jobs?limit=20'),
    // quicker while something runs, so a finished search shows up in the comparison at once
    refetchInterval: (q) => (q.state.data?.jobs.some((j) => j.status === 'queued' || j.status === 'running') ? 1500 : 10000),
  });
/**
 * The trials of one search. While it runs (running = true) they are polled, and each has its outcome and score but not its
 * settings, so they are kept under their own key and never stand in for the finished list that useTrialsOf reads.
 */
export const useTrials = (jobId: string | null, running = false) =>
  useQuery({
    queryKey: running ? ['trials', jobId, 'live'] : ['trials', jobId],
    queryFn: get<{ trials: Trial[]; finished?: boolean }>(`/optimise/${jobId}/trials`),
    enabled: !!jobId,
    refetchInterval: running ? 1500 : false,
    // keep the chart on screen when the search finishes and the key changes, but never show another search's trials
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[1] === jobId ? prev : undefined),
    retry: 0,
  });

/** The trials of several finished searches, in the same order as jobIds. A finished search never changes, so each is fetched once. */
export const useTrialsOf = (jobIds: string[]) =>
  useQueries({
    queries: jobIds.map((id) => ({
      queryKey: ['trials', id],
      queryFn: get<{ trials: Trial[] }>(`/optimise/${id}/trials`),
      staleTime: Infinity,
      retry: 0,
    })),
  });

/** Polls GET /jobs/{id} every second until it is done or failed. */
export function useJob<R>(id: string | null) {
  return useQuery({
    queryKey: ['job', id],
    queryFn: () => call<Job<R>>('GET', `/jobs/${id}`, undefined, 30000, !connection.demo),
    enabled: !!id,
    refetchInterval: (q) => {
      const s = q.state.data?.status;
      return s === 'done' || s === 'failed' ? false : 1000;
    },
  });
}

/** The first test workload builds its Docker image, which can take minutes. */
export const SLOW = 600000;

function useAction<B, R>(method: string, path: (b: B) => string, invalidate: string[], bodyOf?: (b: B) => unknown, timeoutMs?: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: B) => call<R>(method, path(b), bodyOf ? bodyOf(b) : undefined, timeoutMs),
    onSuccess: () => invalidate.forEach((k) => qc.invalidateQueries({ queryKey: [k] })),
  });
}

export const useSetFixMode = () =>
  useAction<FixMode, { fix_mode: FixMode; note: string | null }>('PUT', () => '/fix/mode', ['fix-status', 'overview', 'health'], (mode) => ({ mode }));
export const useWatchAction = () =>
  useAction<'start' | 'stop' | 'check', Watch>('POST', (a) => `/watch/${a}`, ['watch', 'overview', 'incidents']);
export const useReportIncident = () =>
  useAction<{ text: string; source: 'chat' | 'manual' }, Incident>('POST', () => '/incidents', ['incidents', 'overview'], (b) => b);
export const useStartWorkload = () =>
  useAction<{ kind: string; intensity: string; memory_mb?: number }, Workload>('POST', () => '/workloads', ['workloads'], (b) => b, SLOW);
export const useStopWorkload = () => useAction<string, unknown>('DELETE', (c) => `/workloads/${c}`, ['workloads']);
export const useApplyFix = () =>
  useAction<Record<string, unknown>, { job_id: string; dry_run: boolean; settings: unknown; source: string; scenario: string; severity: string }>(
    'POST',
    () => '/fix/apply',
    ['fixes'],
    (b) => b,
    120000,
  );
export const useRollback = () =>
  useAction<string | undefined, Fix>('POST', () => '/fix/rollback', ['fixes', 'overview'], (id) => (id ? { fix_id: id } : undefined));
export const useOptimise = () =>
  useAction<{ scenario: string; severity: string; method: string; budget: number }, { job_id: string }>(
    'POST',
    () => '/optimise',
    ['jobs'],
    (b) => b,
  );

export const useAskStatus = () => useQuery({ queryKey: ['ask-status'], queryFn: get<AskStatus>('/ask/status'), refetchInterval: 30000 });

export function useDemoMode() {
  const [demo, setDemo] = useState(connection.demo);
  useEffect(() => {
    const off = connection.subscribe(setDemo);
    return () => {
      off();
    };
  }, []);
  return demo;
}
