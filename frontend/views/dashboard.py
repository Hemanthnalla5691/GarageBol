"""Home screen: voice job-card creation, live NLU preview, sample inputs and the three status tabs."""
from __future__ import annotations

import streamlit as st

from frontend import api_client as api
from frontend.components import ui
from frontend.components.voice_component import render_voice_component

SAMPLES = [
    ("Activa 5G · Ramesh", "Activa 5G, AP05 CX 4412, Ramesh, engine oil change, rear brake shoe worn, clutch cable jam, general wash."),
    ("Splendor Plus · Kiran", "Splendor Plus, TS09 EQ 8821, Kiran, chain sprocket replacement, front tyre puncture, indicator bulb broken."),
    ("Pulsar 150 · Imran", "Pulsar 150, KA01 MN 3022, Imran, engine oil change, disc pad worn, horn not working, full service."),
]
TABS = ["Waiting Approval", "On Ramp", "Ready for Delivery"]


def _create(text: str, source: str, customer_name: str = "", customer_phone: str = "") -> None:
    ok, job = ui.call(
        api.parse_voice,
        text,
        source,
        customer_phone=customer_phone.strip() or None,
        customer_name=customer_name.strip() or None,
    )
    if ok:
        st.session_state["last_created"] = job["id"]
        st.session_state.pop("_nlu_preview", None)
        ui.flash(f"Job Card {job['job_card_number']} created · Estimated total {ui.inr(job['estimated_total'])}")
        st.rerun()


def _open_latest() -> None:
    ok, jobs = ui.cb_call(api.list_jobs, limit=1)
    if ok and jobs:
        ui.goto("estimate", jobs[0]["id"])
        st.session_state["last_created"] = jobs[0]["id"]
    elif ok:
        ui.flash("No job cards yet - create one first.", "warning")


def _job_card(job: dict, tab: str) -> None:
    approved = ui.is_approved(job)
    has_approved = bool(job["approved_total"])
    amount = job["approved_total"] if has_approved else job["estimated_total"]
    amount_label = "approved" if has_approved else "estimated"
    mech = (f'<div class="gb-meta">👷 Mechanic: <b>{ui.esc(job["assigned_mechanic_name"])}</b></div>'
            if job.get("assigned_mechanic_name") else "")
    phone_html = f' · 📱 {ui.esc(job["customer_phone"])}' if job.get("customer_phone") else ""
    wa_status = job.get("whatsapp_status")
    wa_badge = ui.badge(f"WA: {wa_status}", "blue") if wa_status and wa_status != "Not Sent" else ""
    amber = sum(1 for i in job["line_items"] if i.get("needs_inspection") and i.get("fault_status") != "confirmed_fault")
    amber_html = ui.badge(f"{amber} need inspection / quick price", "amber") if amber and job["status"] == "Waiting Approval" else ""
    with st.container(border=True):
        st.markdown(
            f'<div class="gb-card-title">🏍️ {ui.esc(job["bike_model"])}</div>'
            f'<div class="gb-row">{ui.plate(job["registration_number"])} '
            f'<span class="gb-meta" style="margin:0">👤 {ui.esc(job["customer_name"])}{phone_html}</span></div>'
            f'<div class="gb-amount">{ui.inr(amount)}<small>{amount_label}</small></div>'
            f'<div class="gb-row">{ui.status_badge(job)} {ui.approval_badge(job)} {wa_badge} {amber_html}</div>'
            f'<div class="gb-meta">{ui.esc(job["job_card_number"])} · 🕒 {ui.esc(ui.fmt_ist(job["created_at"]))}</div>{mech}',
            unsafe_allow_html=True,
        )
        jid = job["id"]
        if tab == "Waiting Approval" and not approved:
            st.button("📋 Open Estimate", key=f"act_{tab}_{jid}", type="primary", on_click=ui.goto, args=("estimate", jid))
        else:
            c1, c2 = st.columns(2)
            if tab == "Waiting Approval":
                c1.button("👷 Assign Mechanic", key=f"act_{tab}_{jid}", type="primary", on_click=ui.goto,
                          args=("mechanic", jid), kwargs={"nav_mech_view": "assign"})
            else:
                c1.button("🔧 Track", key=f"act_{tab}_{jid}", type="primary", on_click=ui.goto,
                          args=("mechanic", jid), kwargs={"nav_mech_view": "track", "mech_filter": "all"})
            c2.button("📋 Estimate / WhatsApp", key=f"est_{tab}_{jid}", on_click=ui.goto, args=("estimate", jid))


def render() -> None:
    st.markdown("### 🎙️ Create a Job Card by Voice")
    render_voice_component(api.BROWSER_API_URL, "job_card")

    st.button("🔄 Refresh & Open Latest Job Card", key="open_latest", type="primary", on_click=_open_latest)

    with st.expander("⌨️ Type or paste voice text (with instant NLU slot preview)"):
        text = st.text_area(
            "Vehicle details (speak or type in any order)",
            key="fallback_text",
            height=100,
            placeholder="e.g. customer name as Hemanth, mobile number 9876543210, Activa 5G, AP05 CX 4412, engine oil change",
        )
        c1, c2 = st.columns(2)
        ov_name = c1.text_input("Customer name override (optional)", key="fallback_name")
        ov_phone = c2.text_input("Mobile number override (optional)", key="fallback_phone")
        b1, b2 = st.columns(2)
        if b1.button("🧠 Preview Parsed Fields", key="fallback_preview"):
            if len(text.strip()) < 3:
                st.warning("Please type the vehicle details first.")
            else:
                ok, prev = ui.call(
                    api.preview_voice,
                    text.strip(),
                    "voice_dashboard",
                    customer_phone=ov_phone.strip() or None,
                    customer_name=ov_name.strip() or None,
                )
                if ok:
                    st.session_state["_nlu_preview"] = prev
        if b2.button("Create Digital Job Card", key="fallback_create", type="primary"):
            if len(text.strip()) < 3:
                st.warning("Please type the vehicle details first.")
            else:
                _create(text.strip(), "voice_dashboard", ov_name, ov_phone)

        prev = st.session_state.get("_nlu_preview")
        if prev:
            issues = ", ".join(prev.get("reported_issues") or []) or "Standard service"
            st.markdown(
                f'<div class="gb-slot-bar">'
                f'<span class="gb-slot-chip">👤 {ui.esc(prev["customer_name"])}</span>'
                f'<span class="gb-slot-chip">📱 {ui.esc(prev["customer_phone"] or "No phone")}</span>'
                f'<span class="gb-slot-chip">🏍️ {ui.esc(prev["bike_model"])}</span>'
                f'<span class="gb-slot-chip">🪪 {ui.esc(prev["registration_number"])}</span>'
                f'<span class="gb-slot-chip">💰 {ui.inr(prev["estimated_total"])}</span>'
                f'<span class="gb-slot-chip">🔧 {ui.esc(issues)}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )

    st.markdown("### ⚡ One-tap Sample Voice Inputs")
    st.caption("No microphone needed - tap a sample to create a real job card in MongoDB.")
    sample_cols = st.columns(len(SAMPLES))
    for n, ((label, text), scol) in enumerate(zip(SAMPLES, sample_cols), 1):
        with scol:
            with st.container(border=True):
                st.markdown(f'<div class="gb-card-title">Sample {n}: {ui.esc(label)}</div>'
                            f'<div class="gb-meta">“{ui.esc(text)}”</div>', unsafe_allow_html=True)
                if st.button(f"▶ Use Sample {n}", key=f"sample_btn_{n}"):
                    _create(text, "sample_input")

    last = st.session_state.get("last_created")
    if last:
        st.markdown('<div class="gb-banner gb-banner-green">✅ Latest job card is ready for the service advisor.</div>',
                    unsafe_allow_html=True)
        st.button("➡️ Open Estimate & WhatsApp", key="open_last_created", type="primary", on_click=ui.goto, args=("estimate", last))

    ok, jobs = ui.call(api.list_jobs)
    if not ok:
        return
    counts = {t: sum(1 for j in jobs if j["status"] == t) for t in TABS}
    active_value = sum(
        (j["approved_total"] or j["estimated_total"])
        for j in jobs
        if j["status"] in ("Waiting Approval", "On Ramp", "Ready for Delivery")
    )
    st.markdown("### 🚦 Garage Status")
    st.markdown(
        '<div class="gb-kpi-grid">'
        f'<div class="gb-kpi"><div class="gb-kpi-label">Waiting Approval</div><div class="gb-kpi-val">{counts["Waiting Approval"]}</div></div>'
        f'<div class="gb-kpi"><div class="gb-kpi-label">On Ramp</div><div class="gb-kpi-val">{counts["On Ramp"]}</div></div>'
        f'<div class="gb-kpi"><div class="gb-kpi-label">Ready</div><div class="gb-kpi-val">{counts["Ready for Delivery"]}</div></div>'
        f'<div class="gb-kpi"><div class="gb-kpi-label">Active Pipeline</div><div class="gb-kpi-val">{ui.inr(active_value)}</div></div>'
        '</div>',
        unsafe_allow_html=True,
    )
    tab = st.radio("Status", TABS, key="nav_dash_tab", horizontal=True, label_visibility="collapsed",
                   format_func=lambda t: f"{t} ({counts[t]})")
    shown = [j for j in jobs if j["status"] == tab]
    if not shown:
        st.info(f"No vehicles in “{tab}” right now.", icon="🛵")
    elif len(shown) == 1:
        _job_card(shown[0], tab)
    else:
        grid = st.columns(2)
        for idx, job in enumerate(shown):
            with grid[idx % 2]:
                _job_card(job, tab)
