"""All settings in one place. Values can be overridden in backend/.env."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")


def _env(name, default):
    return os.getenv(name, default)


def _flag(name, default="false"):
    return _env(name, default).strip().lower() in ("1", "true", "yes", "on")


# data: the 79 MB V3 dataset is pointed to, never copied
HPE_DATA = Path(_env("HPE_DATA_DIR", str(Path.home() / "Desktop/Projects/HPE DATA")))
_REPO_V3 = BACKEND_DIR.parent / "data/processed/ALL_MERGED_PREPROCESSED_V3.csv"   # when backend/ sits in the team repo
V3_CSV = Path(_env("V3_CSV", str(_REPO_V3 if _REPO_V3.exists() else HPE_DATA / "ALL_MERGED_PREPROCESSED_V3.csv")))
DATA_DIR = BACKEND_DIR / "data"
RECOMMENDED_CSV = DATA_DIR / "recommended_settings.csv"
SCENARIO_CACHE = DATA_DIR / "scenarios.json"     # built once from the V3 CSV
REPORTS_DIR = Path(_env("REPORTS_DIR", str(HPE_DATA)))

# the six knobs and their safe ranges (shared by the optimiser and remediation; same as Member 3)
KNOBS = ["cpu_cap", "mem_cap", "io_cap", "net_cap", "workers", "priority"]
LO = [0.10, 0.10, 0.10, 0.10, 1.0, 0.0]
HI = [1.00, 1.00, 1.00, 1.00, 16.0, 1.0]

THETA = 0.30           # recovered when the worst resource stress is below this
HORIZON = float(_env("HORIZON_S", "120"))   # seconds to wait for recovery before rolling back
MEASURE_EVERY = float(_env("MEASURE_EVERY_S", "2"))

SCENARIOS = ["cpu_saturation", "memory_pressure", "disk_io_heavy", "network_flood", "multi_resource", "cpu_bursts"]
SEVERITIES = ["low", "medium", "high"]
METHODS = ["random", "bo", "ga"]
MAX_BUDGET = 300

# fixes: nothing real is changed unless AUTO_APPLY is true
AUTO_APPLY = _flag("AUTO_APPLY")
FIX_MODE = _env("FIX_MODE", "approve")      # manual | approve | auto
NET_BASE_MBIT = float(_env("NET_BASE_MBIT", "1000"))   # net_cap 1.0 = this bandwidth
AGENT_LABEL = "hpe.agent"                   # the agent only touches containers carrying this label

# database (Supabase). Without keys the backend keeps everything in memory.
SUPABASE_URL = _env("SUPABASE_URL", "")
SUPABASE_KEY = _env("SUPABASE_SERVICE_ROLE_KEY", "")

# auto-watch: sample every WATCH_EVERY s, open an incident after WATCH_CONFIRM high samples in a row
WATCH = _flag("WATCH", "true")
WATCH_EVERY = float(_env("WATCH_EVERY_S", "5"))
WATCH_CONFIRM = int(_env("WATCH_CONFIRM", "3"))

CORS_ORIGINS = [o.strip() for o in _env("CORS_ORIGINS", "http://localhost:8501").split(",") if o.strip()]
