"""MongoDB connection (Atlas TLS via certifi + Docker/local MongoDB), health ping and indexes."""
from __future__ import annotations

import logging
import time
from typing import Optional

import certifi
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import (
    ConfigurationError,
    OperationFailure,
    PyMongoError,
    ServerSelectionTimeoutError,
)
from pymongo.server_api import ServerApi

from backend import config

log = logging.getLogger("garagebol.db")

_client: Optional[MongoClient] = None
_db: Optional[Database] = None


class AtlasConnectionError(Exception):
    """Raised with a human friendly diagnostic when MongoDB cannot be reached."""


def diagnose(exc: Exception) -> str:
    """Translate low-level pymongo errors into actionable troubleshooting text."""
    text = str(exc)
    low = text.lower()
    if isinstance(exc, OperationFailure) and ("auth" in low or getattr(exc, "code", None) in (8000, 18)):
        return (
            "MongoDB rejected the username/password. Check Database Access credentials "
            "and URL-encode special characters in the password inside MONGODB_URI."
        )
    if "ssl" in low or "tls" in low or "certificate" in low or "handshake" in low:
        return (
            "TLS/SSL handshake with MongoDB Atlas failed. Verify your IP is allowed under "
            "Atlas > Network Access (0.0.0.0/0 for development), run 'pip install -U certifi', and check system time."
        )
    if isinstance(exc, ConfigurationError) or "dns" in low or "srv" in low or "resolution" in low:
        return (
            "DNS/SRV lookup for your MongoDB cluster failed. Verify the host name in MONGODB_URI "
            "and your network connection."
        )
    if isinstance(exc, ServerSelectionTimeoutError) or "timed out" in low or "timeout" in low:
        return (
            "Timed out while contacting MongoDB. Check MONGODB_URI, network access rules, "
            "or ensure the MongoDB container/cluster is running."
        )
    return f"MongoDB error: {text[:300]}"


def get_client() -> MongoClient:
    global _client
    if _client is None:
        ok, message = config.validate_atlas_uri()
        if not ok:
            raise AtlasConnectionError(message)
        try:
            kwargs: dict = {"serverSelectionTimeoutMS": 10000}
            if config.is_atlas_uri():
                kwargs["server_api"] = ServerApi("1")
                kwargs["tlsCAFile"] = certifi.where()
            _client = MongoClient(config.MONGODB_URI, **kwargs)
        except PyMongoError as exc:
            raise AtlasConnectionError(diagnose(exc)) from exc
    return _client


def get_db() -> Database:
    global _db
    if _db is None:
        _db = get_client()[config.DB_NAME]
    return _db


def ping() -> float:
    """Ping MongoDB (admin.command('ping')) and return the latency in milliseconds."""
    started = time.perf_counter()
    try:
        get_client().admin.command("ping")
    except AtlasConnectionError:
        raise
    except PyMongoError as exc:
        raise AtlasConnectionError(diagnose(exc)) from exc
    return round((time.perf_counter() - started) * 1000, 1)


def ensure_indexes(db: Optional[Database] = None) -> None:
    db = db if db is not None else get_db()
    db.spare_parts.create_index([("part_code", ASCENDING)], unique=True)
    db.mechanics.create_index([("code", ASCENDING)], unique=True)
    jc = db.job_cards
    jc.create_index([("registration_number", ASCENDING)])
    jc.create_index([("customer_name", ASCENDING)])
    jc.create_index([("customer_phone", ASCENDING)])
    jc.create_index([("status", ASCENDING)])
    jc.create_index([("assigned_mechanic_id", ASCENDING)])
    jc.create_index([("created_at", DESCENDING)])
    jc.create_index([("job_card_number", ASCENDING)], unique=True)
    insp = db.inspections
    insp.create_index([("registration_number", ASCENDING)])
    insp.create_index([("created_at", DESCENDING)])
    insp.create_index([("inspection_code", ASCENDING)], unique=True)


def init_atlas() -> None:
    """Ping, create indexes and seed reference data (all idempotent)."""
    from backend.seed_db import seed

    ping()
    db = get_db()
    ensure_indexes(db)
    seed(db)
