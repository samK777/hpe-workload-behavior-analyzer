"""HPE Workload Analyser backend. Run: uvicorn app.main:app --port 8000   (API docs at /docs)"""
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import config, errors
from .routes import ask, fix, optimise, system
from .services import containers, diagnosis, docker_setup, features, language, optimiser
from .services.watcher import watcher


def prepare_tests():
    if config.SET_UP_DOCKER:
        out = docker_setup.set_up()
        print("\n> " + ("Docker is ready. Tests and fixes can be used now" if out["ready"] else
                        "Everything is installed. Save your work and restart the computer once. The app then opens by itself" if out.get("restart")
                        else "Docker is not ready yet. The console says what to do when you ask for a test"), flush=True)
    containers.prepare()


@asynccontextmanager
async def lifespan(app):
    if config.V3_CSV.exists() or config.SCENARIO_CACHE.exists():
        optimiser.load_scenarios()          # read the dataset once at start
    if diagnosis.ready():
        diagnosis.load()
        features.sampler.start()            # live samples for the models, 1 per second
    language.load()
    if config.WATCH:
        watcher.start()
    if config.PREPARE:
        threading.Thread(target=prepare_tests, daemon=True, name="prepare").start()
    yield
    watcher.stop()


app = FastAPI(title="HPE Workload Analyser", version="1.0.0", lifespan=lifespan,
              description="Watches a machine, says what is wrong and why, and fixes it with rollback. How to connect a frontend: backend/API.md")
errors.install(app)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_origin_regex=config.CORS_LOCAL, allow_methods=["*"], allow_headers=["*"])
for r in (system.router, ask.router, optimise.router, fix.router):
    app.include_router(r)


# the console (frontend/dist). Its pages are /#/incidents and so on, so it needs only these three addresses
@app.get("/", include_in_schema=False)
def home():
    page = config.CONSOLE_DIR / "index.html"
    return FileResponse(page, headers={"Cache-Control": "no-cache"}) if page.exists() else RedirectResponse("/docs")


@app.get("/favicon.svg", include_in_schema=False)
def icon():
    page = config.CONSOLE_DIR / "favicon.svg"
    return FileResponse(page) if page.exists() else RedirectResponse("/docs")


if (config.CONSOLE_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=config.CONSOLE_DIR / "assets"), name="assets")
