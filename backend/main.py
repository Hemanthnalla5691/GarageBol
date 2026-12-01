"""GarageBol FastAPI application entry point.

Run with:  uvicorn backend.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError

from backend import config
from backend.database import AtlasConnectionError, diagnose, get_db, init_atlas, ping
from backend.routes import history, inspections, job_cards, mechanics, parts

log = logging.getLogger("garagebol.api")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Connect to Atlas, create indexes and seed in the background so /health binds immediately."""
    app.state.startup_error = None

    def _bg_init() -> None:
        try:
            init_atlas()
            log.info("MongoDB ready (db=%s)", config.DB_NAME)
        except AtlasConnectionError as exc:
            app.state.startup_error = str(exc)
            log.error("MongoDB is not available: %s", exc)
        except PyMongoError as exc:
            app.state.startup_error = diagnose(exc)
            log.error("MongoDB startup error: %s", app.state.startup_error)

    threading.Thread(target=_bg_init, daemon=True, name="garagebol-db-init").start()
    yield


app = FastAPI(
    title="GarageBol API",
    version="1.0.0",
    description="Voice-based two-wheeler service management backed by MongoDB Atlas.",
    lifespan=lifespan,
)

# The Streamlit voice component runs inside an iframe and calls this API straight from the browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AtlasConnectionError)
async def atlas_error_handler(_request: Request, exc: AtlasConnectionError):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(PyMongoError)
async def pymongo_error_handler(_request: Request, exc: PyMongoError):
    log.error("MongoDB error: %s", exc)
    return JSONResponse(status_code=503, content={"detail": diagnose(exc)})


@app.get("/health", tags=["system"])
def health():
    """FastAPI status + live MongoDB Atlas ``ping`` latency."""
    info: dict = {"status": "ok", "api": "up", "database": {"connected": False, "db_name": config.DB_NAME}}
    try:
        info["database"]["latency_ms"] = ping()
        info["database"]["connected"] = True
        db = get_db()
        info["database"]["collections"] = {
            "spare_parts": db.spare_parts.count_documents({}),
            "mechanics": db.mechanics.count_documents({}),
            "job_cards": db.job_cards.count_documents({}),
            "inspections": db.inspections.count_documents({}),
        }
    except AtlasConnectionError as exc:
        info["status"] = "degraded"
        info["database"]["error"] = str(exc)
    except PyMongoError as exc:
        info["status"] = "degraded"
        info["database"]["error"] = diagnose(exc)
    return info


@app.get("/", tags=["system"])
def root():
    return {"app": "GarageBol API", "docs": "/docs", "health": "/health"}


for _router in (job_cards.router, inspections.router, parts.router, mechanics.router, history.router):
    app.include_router(_router)
