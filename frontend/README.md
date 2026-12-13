# Frontend: Workload Behavior Analyzer console

The operations console for the HPE Workload Behavior Analyzer & System Optimization Agent, built by HPE CPP2 Group 1.
It is a React + TypeScript single-page app that talks to the FastAPI service in `../backend` through the contract in
[`backend/API.md`](../backend/API.md).

## Run it
`python3 start.py` in the folder above installs, builds and starts everything at http://localhost:8000. To work on the console itself, use two terminals:

```bash
# 1. backend (see backend/README.md)
cd backend && .venv/bin/uvicorn app.main:app --port 8000

# 2. frontend
cd frontend
npm install
npm run dev            # http://localhost:5173
```

The backend already allows any `localhost` origin, so nothing else needs configuring. To serve the frontend from another
address, add that address to `CORS_ORIGINS` in `backend/.env`.

| Command | Does |
|---|---|
| `npm run dev` | development server with hot reload |
| `npm run build` | type-check, then build the static site into `dist/` |
| `npm run build:demo` | the same, but starts in demo mode (for a public preview) |
| `npm run preview` | serve the built `dist/` |
| `npm run lint` | oxlint |
| `npm run data` | rebuild `src/data/research*.json` from the committed V3.3 result tables |

`dist/` is plain static files with relative paths and hash routing (`/#/incidents`), so it can be hosted anywhere:
GitHub Pages, an S3 bucket, nginx, or opened from disk.

### Settings
| Variable | Default | Meaning |
|---|---|---|
| `VITE_API_URL` | the page's own address; `http://localhost:8000` with `npm run dev` | backend address; can also be changed at runtime from the gear icon (kept in the browser) |
| `VITE_DEMO` | `false` | `true` starts in demo mode |

## Screens

| Route | Screen | Backend calls |
|---|---|---|
| `/` | Overview: diagnosis banner, stress per resource, 5-minute chart, agent status, recent incidents and fixes | `/overview` (5 s), `/telemetry/history` (2 s), `/options` |
| `/ask` | Questions in plain words (English, Hindi, Hinglish), a live line of what is being done, buttons to start a test, fix it and undo it, and the live stress of the test and of this computer | `POST /ask/live`, `/ask/status`, `/workloads/{id}/stress`, and the button's own call |
| `/telemetry` | Live charts for CPU, memory, disk and network, busiest programs | `/telemetry/history`, `/telemetry/latest?processes=true` |
| `/diagnosis` | Summary, root-cause signals against the usual level, workload classifier, every member's detector on the same reading | `/diagnose` (5 s) |
| `/incidents` | Incident log with detail drawer, auto-watch start/stop/check, report a problem | `/incidents`, `/incidents/{id}`, `/watch*`, `POST /incidents` |
| `/remediation` | Fix mode, checked plan (Member 1 vs Member 2 after Member 3's rules), test workloads, apply with job progress, history with undo | `/fix/status`, `PUT /fix/mode`, `/recommendations/checked`, `/workloads*`, `POST /fix/apply`, `/jobs/{id}`, `/fixes`, `POST /fix/rollback` |
| `/optimiser` | Start a search, the score of each trial as it arrives, best settings, BO vs GA vs random search on the same case (best score so far per trial), the 18 recommended cases | `POST /optimise`, `/jobs`, `/jobs/{id}`, `/optimise/{id}/trials` (1.5 s while a search runs), `/recommendations` |
| `/research` | The V3.3 HDBSCAN study and its root-cause tables: thresholds, quality checks, clusters, candidates, episodes, 120 strongest records | none: `src/data/research.json` |
| `/models` | How the saved models were trained and scored (GroupKFold, Windows laptop model, detector ROC-AUC) | `/models` |
| `/reports` | The team's PDFs | `/reports`, `/reports/{name}` |

## Honest labels
The backend separates real readings from simulator predictions (`simulated`), and the project documents say anomaly
labels are unsupervised and root-cause outputs are leads, not proof. The UI keeps that visible on every number:

- **Measured**: a real reading from this machine.
- **Simulated**: a prediction of the optimiser's simulator.
- **Lead, not proof**: a root-cause association to validate.
- **V3.3 results**: from the committed result tables.

## Demo mode
If the backend can't be reached, read-only pages switch to responses recorded from the real backend on 13 Dec 2026
(`src/demo/`), including a CPU-saturation incident and a finished optimiser search. A banner says so, and actions
(fixes, workloads, searches) are turned off. The console looks for the backend every 5 seconds and switches back by itself; **Connect to backend** in the banner tries at once.

## Code layout
```
src/
  api/client.ts     fetch wrapper, the backend's error shape, demo fallback, runtime backend URL
  api/hooks.ts      one TanStack Query hook per endpoint, with the polling intervals from API.md
  api/types.ts      response types
  api/demo.ts       demo-mode router over src/demo/*.json
  components/       Layout (sidebar, top bar, banner), charts, shared UI, settings drawer
  pages/            one file per screen, loaded on demand
  lib/              formatting, chart series and the conversation of the Ask page
  styles/app.css    design tokens (light and dark) and components
  data/             V3.3 tables as JSON (built by scripts/build_research_data.py)
```

Stack: React 19, TypeScript (strict), Vite, React Router, TanStack Query, Recharts, lucide icons, Inter and IBM Plex Mono
(bundled, no external font requests).
