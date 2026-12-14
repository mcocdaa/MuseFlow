import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import CORS_ORIGINS
from app.core.db import init_db
from app.api import (
    assets,
    collections,
    supersets,
    stream,
    telemetry,
    recommend,
    scan,
    system,
    ai,
    organize,
    tags,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize SQLite tables and runtime data dirs
    init_db()
    from app.services.library_watcher import start_library_watcher, stop_library_watcher

    start_library_watcher(interval_seconds=600)
    yield
    stop_library_watcher()


app = FastAPI(
    title="MuseFlow API",
    description="Local Media DAM & Algorithmic Streaming Platform",
    version="0.2.0",
    lifespan=lifespan,
)

# Explicit CORS policy: never combine wildcard origins with credentials
_cors_allow_credentials = "*" not in CORS_ORIGINS
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=_cors_allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount API routers
app.include_router(assets.router)
app.include_router(collections.router)
app.include_router(supersets.router)
app.include_router(stream.router)
app.include_router(telemetry.router)
app.include_router(recommend.router)
app.include_router(scan.router)
app.include_router(system.router)
app.include_router(ai.router)
app.include_router(organize.router)
app.include_router(tags.router)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "app": "MuseFlow", "version": "0.2.0"}


# Optional static SPA serving (can be disabled via MUSEFLOW_SERVE_STATIC=0 for pure headless API deployment)
_serve_static = os.getenv("MUSEFLOW_SERVE_STATIC", "1").strip().lower() not in ("0", "false", "no")
_env_frontend_dist = os.getenv("MUSEFLOW_FRONTEND_DIST")
FRONTEND_DIST = (
    Path(_env_frontend_dist).resolve()
    if _env_frontend_dist
    else (Path(__file__).resolve().parent.parent.parent / "frontend" / "dist")
)
if _serve_static and FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="static")
