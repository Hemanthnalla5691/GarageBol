"""Showroom test-ride vehicle inspection module."""
from __future__ import annotations

import streamlit as st

from frontend import api_client as api
from frontend.components import ui
from frontend.components.voice_component import render_voice_component

SAMPLE = "AP05 AB 1234, front brake loose, engine making unusual noise, clutch is tight."
SEVERITY_KIND = {"High": "red", "Medium": "amber", "Low": "grey"}


def _open_latest() -> None:
    ok, items = ui.cb_call(api.list_inspections, 1)
    if ok and items:
        st.session_state["last_inspection"] = items[0]
    elif ok:
        ui.flash("No inspection reports yet.", "warning")


def _report(insp: dict, expanded: bool = False) -> None:
    title = f"{insp['inspection_code']} · {insp['bike_model']} · {insp['registration_number']}"
    with st.expander(title, expanded=expanded):
        st.markdown(
            f'<div class="gb-row">{ui.plate(insp["registration_number"])} '
            f'<span class="gb-meta" style="margin:0">👤 {ui.esc(insp["customer_name"])} · 🧑‍🔧 {ui.esc(insp["inspector_name"])} · '
            f'🕒 {ui.esc(ui.fmt_ist(insp["created_at"]))}</span></div>', unsafe_allow_html=True)
        rows = "".join(
            f'<tr><td><b>{ui.esc(f["component"])}</b><div class="gb-meta">{ui.esc(f["reported_problem"])}</div></td>'
            f'<td>{ui.badge(f["classification"], "amber")}<div class="gb-row">{ui.badge(f["severity"] + " severity", SEVERITY_KIND.get(f["severity"], "grey"))}</div></td>'
            f'<td>{ui.esc(f["suggested_action"])}</td></tr>' for f in insp["structured_findings"])
        st.markdown(
            '<div class="gb-table-wrap"><table class="gb-bill"><thead><tr><th>Component / Problem</th>'
            f'<th>Classification</th><th>Suggested diagnostic action</th></tr></thead><tbody>{rows}</tbody></table></div>',
            unsafe_allow_html=True)
        if insp.get("linked_job_card_id"):
            st.markdown(f'Linked Job Card: **{insp["linked_job_card_number"]}**')
            st.button("➡️ Open linked Job Card (quick-price)", key=f"insp_open_{insp['id']}_{expanded}", type="primary",
                      on_click=ui.goto, args=("estimate", insp["linked_job_card_id"]))


def _submit(transcript: str, inspector: str, model: str, customer: str, phone: str) -> None:
    ok, res = ui.call(api.create_inspection, transcript, inspector, model, customer, phone)
    if ok:
        st.session_state["last_inspection"] = res
        st.session_state["last_created"] = res["linked_job_card_id"]
        ui.flash(f"Inspection {res['inspection_code']} saved · Job Card {res['linked_job_card_number']} created")
        st.rerun()


def render() -> None:
    st.markdown("### 🔍 Showroom Test-Ride Inspection")
    st.caption("After a test ride, speak the findings. GarageBol saves an inspection report AND opens a linked job card "
               "with amber “Needs Inspection / Quick Price” items for the service advisor.")
    render_voice_component(api.BROWSER_API_URL, "inspection")
    st.button("🔄 Refresh & Open Latest Report", key="insp_refresh", type="primary", on_click=_open_latest)

    st.markdown("### ⚡ One-tap Sample")
    with st.container(border=True):
        st.markdown(f'<div class="gb-meta">“{ui.esc(SAMPLE)}”</div>', unsafe_allow_html=True)
        if st.button("▶ Use Sample Inspection", key="insp_sample"):
            _submit(SAMPLE, "Sample Inspector", "", "", "")

    with st.expander("⌨️ Type or paste the inspection note"):
        text = st.text_area("Inspection note", key="insp_text", height=100, placeholder=SAMPLE)
        c1, c2 = st.columns(2)
        inspector = c1.text_input("Inspector name (optional)", key="insp_inspector")
        model = c2.text_input("Bike model (optional)", key="insp_model")
        customer = c1.text_input("Customer name (optional)", key="insp_customer")
        phone = c2.text_input("Phone number (optional)", key="insp_phone")
        if st.button("Record Inspection", key="insp_record", type="primary"):
            if len(text.strip()) < 3:
                st.warning("Please type the inspection note first.")
            else:
                _submit(text.strip(), inspector, model, customer, phone)

    latest = st.session_state.get("last_inspection")
    if latest:
        st.markdown("### 🆕 Latest Inspection Report")
        _report(latest, expanded=True)

    ok, items = ui.call(api.list_inspections, 15)
    if ok and items:
        st.markdown("### 🗂️ Recent Inspection Reports")
        for insp in items:
            _report(insp)
