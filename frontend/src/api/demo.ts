/**
 * Demo mode: responses recorded from the real backend on 2026-12-13 (see src/demo/README.md).
 * Only read calls are answered. Actions explain that they need the backend.
 */
import { ApiError } from './client';
import health from '../demo/health.json';
import options from '../demo/options.json';
import overview from '../demo/overview.json';
import history from '../demo/history.json';
import diagnose from '../demo/diagnose.json';
import models from '../demo/models.json';
import reports from '../demo/reports.json';
import recommendations from '../demo/recommendations.json';
import checked from '../demo/checked.json';
import scenarios from '../demo/scenarios.json';
import watch from '../demo/watch.json';
import fixStatus from '../demo/fix_status.json';
import incidents from '../demo/incidents.json';
import job from '../demo/job.json';
import trials from '../demo/trials.json';

const DOCKER =
  'Docker is not running in the demo, so test workloads and fixes are not available. Start the backend with Docker to use them.';

export function demoResponse(method: string, rawPath: string): unknown {
  const [path, query = ''] = rawPath.split('?');
  const q = new URLSearchParams(query);
  if (method !== 'GET') {
    return new ApiError(503, 'demo_mode', 'This is demo data. Start the backend to run actions (see Settings).');
  }
  switch (path) {
    case '/health':
      return health;
    case '/options':
      return options;
    case '/overview':
      return overview;
    case '/telemetry/history':
      return history;
    case '/telemetry/latest':
      return {
        telemetry: (overview as { telemetry: unknown }).telemetry,
        stress: (overview as { stress: unknown }).stress,
        top_processes: (diagnose as { root_cause: { busiest_programs: unknown } }).root_cause.busiest_programs,
        simulated: false,
      };
    case '/diagnose':
      return diagnose;
    case '/models':
      return models;
    case '/reports':
      return reports;
    case '/recommendations': {
      const s = q.get('scenario');
      const v = q.get('severity');
      const all = (recommendations as { recommendations: { scenario: string; severity: string }[] }).recommendations;
      return { recommendations: all.filter((r) => (!s || r.scenario === s) && (!v || r.severity === v)), simulated: true };
    }
    case '/recommendations/checked':
      if (q.get('scenario') === 'cpu_saturation' && q.get('severity') === 'high') return checked;
      return new ApiError(503, 'demo_mode', 'The demo has the checked plan for cpu_saturation / high only.');
    case '/scenarios':
      return scenarios;
    case '/watch':
      return watch;
    case '/fix/status':
      return fixStatus;
    case '/incidents':
      return incidents;
    case '/ask/status':
      return { translator: { available: false, model: null, note: 'demo data' }, examples: ['Why is my laptop slow?', 'What is using my memory?', 'What does stress mean?'] };
    case '/fixes':
      return { fixes: [] };
    case '/workloads':
      return new ApiError(503, 'docker_unavailable', DOCKER);
    case '/jobs':
      return { jobs: [job] };
  }
  if (path.startsWith('/jobs/')) return job;
  if (path.startsWith('/optimise/') && path.endsWith('/trials')) return trials;
  if (path.startsWith('/incidents/')) {
    const row = (incidents as { incidents: { id: string }[] }).incidents.find((i) => path.endsWith(i.id));
    return row ? { ...row, fixes: [] } : new ApiError(404, 'not_found', 'no such incident');
  }
  return new ApiError(404, 'not_found', 'Not available in demo mode.');
}
