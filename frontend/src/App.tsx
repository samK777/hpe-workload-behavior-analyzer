import { lazy, Suspense } from 'react';
import { HashRouter, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { Skeleton } from './components/ui';
import Overview from './pages/Overview';

// Pages other than the home screen load on demand, so the first screen is quick.
const Ask = lazy(() => import('./pages/Ask'));
const Telemetry = lazy(() => import('./pages/Telemetry'));
const Diagnosis = lazy(() => import('./pages/Diagnosis'));
const Incidents = lazy(() => import('./pages/Incidents'));
const Remediation = lazy(() => import('./pages/Remediation'));
const Optimiser = lazy(() => import('./pages/Optimiser'));
const Research = lazy(() => import('./pages/Research'));
const Models = lazy(() => import('./pages/Models'));
const Reports = lazy(() => import('./pages/Reports'));
const NotFound = lazy(() => import('./pages/NotFound'));

const Loading = () => (
  <div className="stack">
    <Skeleton h={32} w={280} />
    <Skeleton h={120} />
    <Skeleton h={260} />
  </div>
);

export function App() {
  return (
    <HashRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Overview />} />
          {(
            [
              ['ask', Ask],
              ['telemetry', Telemetry],
              ['diagnosis', Diagnosis],
              ['incidents', Incidents],
              ['remediation', Remediation],
              ['optimiser', Optimiser],
              ['research', Research],
              ['models', Models],
              ['reports', Reports],
              ['*', NotFound],
            ] as const
          ).map(([path, Page]) => (
            <Route
              key={path}
              path={path}
              element={
                <Suspense fallback={<Loading />}>
                  <Page />
                </Suspense>
              }
            />
          ))}
        </Route>
      </Routes>
    </HashRouter>
  );
}
