import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  BookOpen,
  Cpu,
  FileText,
  Gauge,
  LayoutDashboard,
  Menu,
  MessageCircleQuestion,
  Moon,
  Settings as SettingsIcon,
  ShieldCheck,
  Siren,
  Stethoscope,
  Sun,
  Wrench,
} from 'lucide-react';
import { useAskStatus, useDemoMode, useHealth, useOverview } from '../api/hooks';
import { probeBackend, getApiUrl } from '../api/client';
import { Badge } from './ui';
import { ErrorBoundary } from './ErrorBoundary';
import { SettingsDialog } from './SettingsDialog';

const NAV = [
  {
    group: 'Monitor',
    items: [
      { to: '/', label: 'Overview', icon: LayoutDashboard },
      { to: '/ask', label: 'Ask in plain words', icon: MessageCircleQuestion },
      { to: '/telemetry', label: 'Live telemetry', icon: Activity },
      { to: '/diagnosis', label: 'Diagnosis & root cause', icon: Stethoscope },
      { to: '/incidents', label: 'Incidents', icon: Siren, badge: true },
    ],
  },
  {
    group: 'Act',
    items: [
      { to: '/remediation', label: 'Safe remediation', icon: Wrench },
      { to: '/optimiser', label: 'Optimiser', icon: Gauge },
    ],
  },
  {
    group: 'Research & governance',
    items: [
      { to: '/research', label: 'V3.3 anomaly study', icon: BarChart3 },
      { to: '/models', label: 'Models & evaluation', icon: Cpu },
      { to: '/reports', label: 'Reports', icon: FileText },
    ],
  },
];

const DEMO_BUILD = import.meta.env.VITE_DEMO === 'true';

const TITLES: Record<string, [string, string]> = {
  '/': ['Monitor', 'Overview'],
  '/ask': ['Monitor', 'Ask in plain words'],
  '/telemetry': ['Monitor', 'Live telemetry'],
  '/diagnosis': ['Monitor', 'Diagnosis & root cause'],
  '/incidents': ['Monitor', 'Incidents'],
  '/remediation': ['Act', 'Safe remediation'],
  '/optimiser': ['Act', 'Optimiser'],
  '/research': ['Research', 'V3.3 anomaly study'],
  '/models': ['Governance', 'Models & evaluation'],
  '/reports': ['Governance', 'Reports'],
};

export function Layout() {
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [settings, setSettings] = useState(false);
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    try {
      return (localStorage.getItem('wba.theme') as 'light' | 'dark') || 'light';
    } catch {
      return 'light';
    }
  });
  const demo = useDemoMode();
  const health = useHealth();
  const overview = useOverview();
  const online = useAskStatus().data?.online;
  const openIncidents = (overview.data?.open_incident ? 1 : 0) + (overview.data?.open_container_incidents?.length ?? 0);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem('wba.theme', theme);
    } catch {
      /* ignore */
    }
  }, [theme]);
  useEffect(() => {
    const [, page] = TITLES[pathname] ?? ['', ''];
    document.title = `${page ? page + ' · ' : ''}Workload Behavior Analyzer`;
  }, [pathname]);

  const [group, page] = TITLES[pathname] ?? ['', ''];
  const up = !demo && health.data?.status === 'ok';

  return (
    <div className="shell">
      <aside className={`sidebar ${open ? 'open' : ''}`} aria-label="Main navigation">
        <div className="brand">
          <div className="brand-mark">
            <ShieldCheck size={18} aria-hidden />
          </div>
          <div>
            <div className="brand-name">Workload Behavior Analyzer</div>
            <div className="brand-sub">HPE CPP2 · Group 1</div>
          </div>
        </div>
        {NAV.map((g) => (
          <nav key={g.group} aria-label={g.group}>
            <div className="nav-group">{g.group}</div>
            {g.items.map(({ to, label, icon: Icon, badge }) => (
              <NavLink key={to} to={to} end={to === '/'} onClick={() => setOpen(false)} className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <Icon size={17} aria-hidden />
                {label}
                {badge && openIncidents > 0 && <span className="nav-badge">{openIncidents}</span>}
              </NavLink>
            ))}
          </nav>
        ))}
        <div className="sidebar-foot">
          <div>
            Backend{' '}
            {demo ? (
              <span style={{ color: '#fdba74' }}>● demo data</span>
            ) : up ? (
              <span style={{ color: '#6ee7b7' }}>● connected</span>
            ) : (
              <span style={{ color: '#fca5a5' }}>● checking…</span>
            )}
          </div>
          <div className="mono" style={{ fontSize: 11, wordBreak: 'break-all' }}>
            {demo ? 'recorded responses' : getApiUrl()}
          </div>
          <div style={{ marginTop: 6 }}>
            <BookOpen size={12} aria-hidden style={{ verticalAlign: -1 }} />{' '}
            <a href="https://github.com/samK777/hpe-workload-behavior-analyzer" target="_blank" rel="noreferrer" style={{ color: 'inherit' }}>
              Repository
            </a>
          </div>
        </div>
      </aside>
      {open && <div className="drawer-backdrop" style={{ zIndex: 44 }} onClick={() => setOpen(false)} />}

      <div className="main">
        <header className="topbar">
          <button className="btn icon ghost menu-btn" aria-label="Open navigation" onClick={() => setOpen(true)}>
            <Menu size={18} />
          </button>
          <div className="crumbs">
            {group && <span>{group}</span>}
            {group && <span aria-hidden>/</span>}
            <strong>{page}</strong>
          </div>
          <div className="topbar-right">
            <span className="hide-sm">
              {health.data && (
                <Badge tone={health.data.auto_apply ? 'warn' : 'neutral'} title="Fix mode and whether fixes are really applied">
                  Fix mode: {health.data.fix_mode}
                  {health.data.auto_apply ? ' · live' : ' · dry run'}
                </Badge>
              )}
            </span>
            {!demo && online && (
              <Badge tone={online.active ? 'ok' : 'neutral'} dot title={online.active ? `The online AI answers questions on the Ask page (${online.model})` : `The Ask page uses its own answers: ${online.note}`}>
                {online.active ? 'Groq active' : 'Groq offline'}
              </Badge>
            )}
            <span className="hide-sm">
              {overview.data && (
                <Badge tone={overview.data.watching ? 'ok' : 'neutral'} dot>
                  {overview.data.watching ? 'Auto-watch on' : 'Auto-watch off'}
                </Badge>
              )}
            </span>
            <button
              className="btn icon ghost"
              aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
              onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
            >
              {theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}
            </button>
            <button className="btn icon ghost" aria-label="Connection settings" onClick={() => setSettings(true)}>
              <SettingsIcon size={17} />
            </button>
            <div className="avatar" aria-label="HPE CPP2 Group 1" title="HPE CPP2 Group 1">
              G1
            </div>
          </div>
        </header>
        {demo && (
          <div className="demo-banner" role="status">
            <span>
              <strong>Demo mode:</strong>{' '}
              {DEMO_BUILD ? 'responses recorded from the real backend.' : <>no backend at <span className="mono">{getApiUrl()}</span>, showing recorded responses.</>}{' '}
              Actions are off.
            </span>
            <button className="btn sm" style={{ marginLeft: 'auto' }} onClick={() => probeBackend()}>
              Connect to backend
            </button>
            <button className="btn sm ghost" onClick={() => setSettings(true)}>
              Settings
            </button>
          </div>
        )}
        <main className="content" id="main">
          <ErrorBoundary key={pathname}>
            <Outlet />
          </ErrorBoundary>
        </main>
      </div>
      {settings && <SettingsDialog onClose={() => setSettings(false)} />}
    </div>
  );
}
