"""Configuration, IST time helpers and Indian-rupee formatting for GarageBol."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _clean(value: str | None, default: str = "") -> str:
    value = (value if value is not None else default).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1].strip()
    return value


MONGODB_URI: str = _clean(os.getenv("MONGODB_URI"))
DB_NAME: str = _clean(os.getenv("DB_NAME"), "garagebol_db") or "garagebol_db"
API_BASE_URL: str = _clean(os.getenv("API_BASE_URL"), "http://127.0.0.1:8000").rstrip("/")
API_INTERNAL_URL: str = _clean(os.getenv("API_INTERNAL_URL"), API_BASE_URL).rstrip("/")
FRONTEND_PUBLIC_URL: str = _clean(os.getenv("FRONTEND_PUBLIC_URL"), "http://localhost:8501").rstrip("/")

# Optional LLM structured NLU keys (built-in NLU slot model runs without them)
GEMINI_API_KEY: str = _clean(os.getenv("GEMINI_API_KEY"))
GEMINI_MODEL: str = _clean(os.getenv("GEMINI_MODEL"), "gemini-2.0-flash")
OPENAI_API_KEY: str = _clean(os.getenv("OPENAI_API_KEY"))
OPENAI_BASE_URL: str = _clean(os.getenv("OPENAI_BASE_URL"), "https://api.openai.com/v1").rstrip("/")
OPENAI_MODEL: str = _clean(os.getenv("OPENAI_MODEL"), "gpt-4o-mini")

# Optional Meta WhatsApp Business Cloud API credentials (auto-bot simulator works without them)
WHATSAPP_ACCESS_TOKEN: str = _clean(os.getenv("WHATSAPP_ACCESS_TOKEN"))
WHATSAPP_PHONE_NUMBER_ID: str = _clean(os.getenv("WHATSAPP_PHONE_NUMBER_ID"))
WHATSAPP_VERIFY_TOKEN: str = _clean(os.getenv("WHATSAPP_VERIFY_TOKEN"), "garagebol-verify")
WHATSAPP_BUSINESS_NUMBER: str = _clean(os.getenv("WHATSAPP_BUSINESS_NUMBER"), "GarageBol Official Business")

# --------------------------------------------------------------------------- time
IST = timezone(timedelta(hours=5, minutes=30), name="IST")


def now_ist() -> datetime:
    return datetime.now(IST)


def now_ist_iso() -> str:
    """Current India Standard Time as an ISO-8601 string (sortable, millisecond precision)."""
    return now_ist().isoformat(timespec="milliseconds")


# --------------------------------------------------------------------------- money
def format_inr(amount: float | int | None) -> str:
    """Format a number as Indian Rupees with Indian digit grouping: 123456 -> ₹1,23,456."""
    n = int(round(float(amount or 0)))
    sign = "-" if n < 0 else ""
    digits = str(abs(n))
    if len(digits) <= 3:
        grouped = digits
    else:
        head, tail = digits[:-3], digits[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        grouped = ",".join(groups + [tail])
    return f"{sign}₹{grouped}"


# --------------------------------------------------------------------------- mongo uri
def is_atlas_uri(uri: str | None = None) -> bool:
    low = (MONGODB_URI if uri is None else uri).lower()
    return low.startswith("mongodb+srv://") or ".mongodb.net" in low


def validate_atlas_uri(uri: str | None = None) -> tuple[bool, str]:
    """Return (ok, message). Accepts MongoDB Atlas SRV URIs and standard mongodb:// URIs."""
    uri = MONGODB_URI if uri is None else uri
    if not uri:
        return False, (
            "MONGODB_URI is empty. Copy .env.example to .env and set MONGODB_URI "
            "(e.g. mongodb+srv://... for Atlas or mongodb://mongo:27017/garagebol_db for Docker)."
        )
    if "<" in uri or ">" in uri:
        return False, (
            "MONGODB_URI still contains placeholders such as <username>/<password>. "
            "Replace them with your real database credentials (no angle brackets)."
        )
    low = uri.lower()
    if not (low.startswith("mongodb+srv://") or low.startswith("mongodb://")):
        return False, (
            "MONGODB_URI must start with mongodb+srv:// (MongoDB Atlas) or mongodb:// (local/Docker MongoDB)."
        )
    return True, "ok"
