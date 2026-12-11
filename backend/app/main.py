"""HPE Workload Analyser backend. Run: uvicorn app.main:app --port 8000   (API docs at /docs)"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .routes import fix, optimise, system
from .services import diagnosis, features, optimiser
from .services.watcher import watcher


@asynccontextmanager
async def lifespan(app):
    if config.V3_CSV.exists() or config.SCENARIO_CACHE.exists():
        optimiser.load_scenarios()          # read the dataset once at start
    if diagnosis.ready():
        diagnosis.load()
        features.sampler.start()            # live samples for the models, 1 per second
    if config.WATCH:
        watcher.start()
    yield
    watcher.stop()


app = FastAPI(title="HPE Workload Analyser - Optimisation Agent", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
for r in (system.router, optimise.router, fix.router):
    app.include_router(r)
