"""Resilient HTTP client used by the Streamlit UI to call the GarageBol FastAPI backend."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# Browser JS (inside Streamlit iframe) reaches FastAPI via BROWSER_API_URL (localhost:8000)
BROWSER_API_URL = (os.getenv("API_BASE_URL") or "http://127.0.0.1:8000").strip().strip("\"'").rstrip("/")
# Streamlit Python server reaches FastAPI via API_INTERNAL_URL (http://backend:8000 in Docker)
API_BASE_URL = (os.getenv("API_INTERNAL_URL") or BROWSER_API_URL).strip().strip("\"'").rstrip("/")
CONNECT_TIMEOUT = 5
READ_TIMEOUT = 45

_session = requests.Session()


class ApiError(Exception):
    """Clean, user-presentable API failure (never a raw traceback)."""

    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


def _detail(response: requests.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        return response.text[:300] or f"HTTP {response.status_code}"
    detail = data.get("detail", data) if isinstance(data, dict) else data
    if isinstance(detail, list):  # FastAPI / Pydantic validation errors
        parts = []
        for err in detail:
            loc = ".".join(str(p) for p in err.get("loc", []) if p != "body")
            parts.append(f"{loc}: {err.get('msg')}" if loc else str(err.get("msg")))
        return "; ".join(parts)
    return str(detail)


def _request(method: str, path: str, **kwargs: Any) -> Any:
    url = f"{API_BASE_URL}{path}"
    try:
        response = _session.request(method, url, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), **kwargs)
    except requests.ConnectionError:
        raise ApiError(
            f"Cannot reach the GarageBol API at {API_BASE_URL}. "
            "Start it with `python run_garagebol.py` (or `docker compose up`).",
            0,
        )
    except requests.Timeout:
        raise ApiError("The GarageBol API took too long to answer (database may be slow). Please retry.", 0)
    except requests.RequestException as exc:  # pragma: no cover
        raise ApiError(f"Network error: {exc}", 0)
    if response.status_code >= 400:
        raise ApiError(_detail(response), response.status_code)
    if not response.content:
        return None
    return response.json()


# ----------------------------------------------------------------------------- system
def health() -> dict:
    return _request("GET", "/health")


# ----------------------------------------------------------------------------- job cards
def preview_voice(
    transcript: str,
    source: str = "voice_dashboard",
    customer_phone: Optional[str] = None,
    customer_name: Optional[str] = None,
) -> dict:
    body: dict[str, Any] = {"transcript": transcript, "source": source}
    if customer_phone:
        body["customer_phone"] = customer_phone
    if customer_name:
        body["customer_name"] = customer_name
    return _request("POST", "/api/voice/preview", json=body)


def parse_voice(
    transcript: str,
    source: str = "voice_dashboard",
    customer_phone: Optional[str] = None,
    customer_name: Optional[str] = None,
) -> dict:
    body: dict[str, Any] = {"transcript": transcript, "source": source}
    if customer_phone:
        body["customer_phone"] = customer_phone
    if customer_name:
        body["customer_name"] = customer_name
    return _request("POST", "/api/voice/parse", json=body)


def list_jobs(status: Optional[str] = None, mechanic_id: Optional[str] = None,
              approval_status: Optional[str] = None, search: Optional[str] = None,
              limit: int = 200) -> list[dict]:
    params = {k: v for k, v in {
        "status": status, "mechanic_id": mechanic_id, "approval_status": approval_status,
        "search": search, "limit": limit}.items() if v not in (None, "")}
    return _request("GET", "/api/job-cards", params=params)


def get_job(job_id: str) -> dict:
    return _request("GET", f"/api/job-cards/{job_id}")


def update_estimate(job_id: str, payload: dict) -> dict:
    return _request("PUT", f"/api/job-cards/{job_id}/estimate", json=payload)


def set_fault(job_id: str, item_id: str, confirmed: bool) -> dict:
    return _request("PATCH", f"/api/job-cards/{job_id}/fault", json={"item_id": item_id, "confirmed": confirmed})


def whatsapp_preview(job_id: str, kind: Optional[str] = None) -> dict:
    params = {"kind": kind} if kind else None
    return _request("GET", f"/api/job-cards/{job_id}/whatsapp-preview", params=params)


def whatsapp_send(job_id: str, kind: Optional[str] = None) -> dict:
    params = {"kind": kind} if kind else None
    return _request("POST", f"/api/job-cards/{job_id}/whatsapp-send", params=params)


def whatsapp_reply(job_id: str, message: str) -> dict:
    return _request("POST", f"/api/job-cards/{job_id}/whatsapp-reply", json={"message": message})


def customer_customize(
    job_id: str,
    keep_item_ids: list[str],
    added_part_codes: list[str],
    custom_issues: list[str],
    remark: str = "",
    auto_approve: bool = False,
) -> dict:
    return _request(
        "POST",
        f"/api/job-cards/{job_id}/customer-customize",
        json={
            "keep_item_ids": keep_item_ids,
            "added_part_codes": added_part_codes,
            "custom_issues": custom_issues,
            "remark": remark,
            "auto_approve": auto_approve,
        },
    )


def update_final_prices(job_id: str, item_prices: dict[str, int], remark: str = "") -> dict:
    return _request(
        "PATCH",
        f"/api/job-cards/{job_id}/final-prices",
        json={"item_prices": item_prices, "remark": remark},
    )


def customer_action(job_id: str, action: str, optional_selection: Optional[dict] = None, remark: str = "") -> dict:
    return _request("POST", f"/api/job-cards/{job_id}/customer-action", json={
        "action": action, "optional_selection": optional_selection or {}, "remark": remark})


def create_revision(job_id: str, reason: str, items: list[dict]) -> dict:
    return _request("POST", f"/api/job-cards/{job_id}/revised-estimate", json={"reason": reason, "items": items})


def revision_action(job_id: str, action: str, remark: str = "") -> dict:
    return _request("POST", f"/api/job-cards/{job_id}/revised-estimate/action",
                    json={"action": action, "remark": remark})


def assign_mechanic(job_id: str, mechanic_id: str) -> dict:
    return _request("POST", f"/api/job-cards/{job_id}/assign", json={"mechanic_id": mechanic_id})


def set_status(job_id: str, status: str, final_cost: Optional[int] = None) -> dict:
    body: dict[str, Any] = {"status": status}
    if final_cost is not None:
        body["final_cost"] = final_cost
    return _request("PATCH", f"/api/job-cards/{job_id}/status", json=body)


# ----------------------------------------------------------------------------- inspections / parts / mechanics / history
def create_inspection(transcript: str, inspector_name: str = "", bike_model: str = "",
                      customer_name: str = "", customer_phone: str = "") -> dict:
    body = {"transcript": transcript, "inspector_name": inspector_name, "bike_model": bike_model,
            "customer_name": customer_name, "customer_phone": customer_phone}
    return _request("POST", "/api/inspections", json={k: v for k, v in body.items() if v not in (None, "")})


def list_inspections(limit: int = 15) -> list[dict]:
    return _request("GET", "/api/inspections", params={"limit": limit})


def list_parts(q: Optional[str] = None) -> list[dict]:
    return _request("GET", "/api/parts", params={"q": q} if q else None)


def add_part(payload: dict) -> dict:
    return _request("POST", "/api/parts", json=payload)


def list_mechanics() -> list[dict]:
    return _request("GET", "/api/mechanics")


def search_history(q: str = "") -> dict:
    return _request("GET", "/api/history/search", params={"q": q})
