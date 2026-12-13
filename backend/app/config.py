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
LEARNED_FILE = Path(_env("LEARNED_FILE", str(DATA_DIR / "learned.jsonl")))        # what real fixes taught this computer
SRC_DIR = BACKEND_DIR.parent / "src"             # the team's scripts, see core/
RECOMMENDED_CSV = SRC_DIR / "optimization/safe_remediation/member2_recommended_settings.csv"
ACTIONS_CSV = SRC_DIR / "optimization/safe_remediation/member1_recommended_actions.csv"
SCENARIO_CACHE = DATA_DIR / "scenarios.json"     # built once from the V3 CSV
REPORT_DIRS = [Path(p) for p in _env("REPORTS_DIR", "").split(os.pathsep) if p] or [
    BACKEND_DIR.parent / d for d in ("docs", "src", "results")] + [HPE_DATA]     # the team's PDFs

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
FIX_MODES = ["manual", "approve", "auto"]
FIX_MODE = _env("FIX_MODE", "approve") if _env("FIX_MODE", "approve") in FIX_MODES else "approve"    # PUT /fix/mode changes it until a restart
AGENT_LABEL = "hpe.agent"                   # the agent only touches containers carrying this label

# database (Supabase). Without keys the backend keeps everything in memory.
SUPABASE_URL = _env("SUPABASE_URL", "")
SUPABASE_KEY = _env("SUPABASE_SERVICE_ROLE_KEY", "")

# auto-watch: sample every WATCH_EVERY s, open an incident after WATCH_CONFIRM high samples in a row
WATCH = _flag("WATCH", "true")
WATCH_EVERY = float(_env("WATCH_EVERY_S", "5"))
WATCH_CONFIRM = int(_env("WATCH_CONFIRM", "3"))

# a frontend on this machine works on any port without setup; add other addresses in CORS_ORIGINS, separated by commas
CORS_ORIGINS = [o.strip().rstrip("/") for o in _env("CORS_ORIGINS", "").split(",") if o.strip()]
CORS_LOCAL = r"https?://(localhost|127\.0\.0\.1)(:\d+)?"

# the translator: a free language model on this computer (Ollama). It only handles wording: other languages, unclear sentences and
# simple explanations. It never diagnoses, never picks a fix and cannot start anything. Everything works without it
TRANSLATOR = _env("TRANSLATOR", "ollama").strip().lower()          # ollama or off
OLLAMA_URL = _env("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
TRANSLATOR_MODEL = _env("TRANSLATOR_MODEL", "")                    # empty = the best Qwen that is installed

# running in GitHub Codespaces: another computer than the person's own, and its connection gives up on slow answers
LENT = _env("CODESPACES", "") == "true"

# get the test box ready right after the start, so that the first test is quick (start.py turns it on)
PREPARE = _env("PREPARE_TESTS", "") == "true"
# install Docker in the background after the start: start.py sets this only when the person said yes to it
SET_UP_DOCKER = _env("SET_UP_DOCKER", "") == "true"

# the built console (frontend/dist), served at / so one address is enough
CONSOLE_DIR = Path(_env("CONSOLE_DIR", str(BACKEND_DIR.parent / "frontend/dist")))
