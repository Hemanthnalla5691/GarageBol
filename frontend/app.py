"""GarageBol - Streamlit entry point.  Run with:  streamlit run frontend/app.py"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="GarageBol", page_icon="🏍️", layout="centered", initial_sidebar_state="collapsed")

from frontend import api_client as api  # noqa: E402
from frontend.components import ui  # noqa: E402
from frontend.components.styles import inject_css  # noqa: E402
from frontend.views import dashboard, estimate_approval, inspection, mechanic_view, service_history  # noqa: E402

VIEWS = {
    "dashboard": dashboard.render,
    "inspection": inspection.render,
    "estimate": estimate_approval.render,
    "mechanic": mechanic_view.render,
    "history": service_history.render,
}


def _connection_guard() -> dict | None:
    """Return the /health payload, or show a clean diagnostic and return None."""
    cached = st.session_state.get("_health")
    if cached and time.time() - cached[0] < 20:
        return cached[1]
    try:
        health = api.health()
    except api.ApiError as exc:
        st.markdown('<div class="gb-header"><div class="gb-brand">🏍️ GarageBol<small>Voice Service Desk</small></div></div>',
                    unsafe_allow_html=True)
        st.error(f"**Backend not reachable.** {exc}", icon="🔌")
        st.button("🔄 Retry", key="retry_backend", type="primary")
        return None
    if not health.get("database", {}).get("connected"):
        st.markdown('<div class="gb-header"><div class="gb-brand">🏍️ GarageBol<small>Voice Service Desk</small></div></div>',
                    unsafe_allow_html=True)
        st.error("**Database is not connected.**\n\n" + str(health.get("database", {}).get("error", "Unknown error")), icon="☁️")
        st.markdown("Fix the problem (see README → *Troubleshooting*), restart the backend and press retry.")
        st.button("🔄 Retry connection", key="retry_atlas", type="primary")
        return None
    st.session_state["_health"] = (time.time(), health)
    return health


def _header() -> None:
    counts = {"Waiting Approval": 0, "On Ramp": 0, "Ready for Delivery": 0}
    try:
        for job in api.list_jobs():
            if job["status"] in counts:
                counts[job["status"]] += 1
    except api.ApiError:
        pass
    st.markdown(
        '<div class="gb-header"><div class="gb-brand">🏍️ GarageBol<small>Voice NLU service desk · Automated WhatsApp</small></div>'
        '<div class="gb-pills">'
        f'<span class="gb-pill amber">Waiting<b>{counts["Waiting Approval"]}</b></span>'
        f'<span class="gb-pill blue">On Ramp<b>{counts["On Ramp"]}</b></span>'
        f'<span class="gb-pill green">Ready<b>{counts["Ready for Delivery"]}</b></span>'
        "</div></div>",
        unsafe_allow_html=True,
    )


def _render_customer_portal(job_id: str) -> None:
    """Focused mobile customer customize & approval portal opened from WhatsApp link."""
    st.markdown(
        '<div class="gb-header"><div class="gb-brand">🏍️ GarageBol<small>Customer Estimate & Customize Portal</small></div></div>',
        unsafe_allow_html=True,
    )
    ui.render_flash()
    ok, job = ui.call(api.get_job, job_id)
    if not ok:
        if st.button("⬅️ Back to Garage Desk", key="portal_back_err"):
            st.query_params.clear()
            st.rerun()
        return
    with st.container(border=True):
        st.markdown(
            f'<div class="gb-card-title">{ui.esc(job["job_card_number"])} · 🏍️ {ui.esc(job["bike_model"])}</div>'
            f'<div class="gb-row">{ui.plate(job["registration_number"])} <span class="gb-meta" style="margin:0">👤 {ui.esc(job["customer_name"])}</span></div>'
            f'<div class="gb-row">{ui.status_badge(job)} {ui.approval_badge(job)}</div>',
            unsafe_allow_html=True,
        )
    estimate_approval.render_customer_customize_form(job, standalone=True)
    if st.button("⬅️ Open Full Garage Desk", key="portal_back_desk"):
        st.query_params.clear()
        ui.goto("estimate", job_id)
        st.rerun()


def main() -> None:
    inject_css()
    if _connection_guard() is None:
        return
    portal_job = st.query_params.get("portal")
    if portal_job:
        _render_customer_portal(str(portal_job))
        return
    _header()
    st.session_state.setdefault("nav_page", "dashboard")
    page = st.radio("Navigate", [k for k, _ in PAGES_MAP], key="nav_page", horizontal=True, label_visibility="collapsed",
                    format_func=lambda k: dict(PAGES_MAP)[k])
    ui.render_flash()
    VIEWS[page]()


PAGES_MAP = ui.PAGES
main()
