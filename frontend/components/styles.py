"""Outdoor-readable, mobile-first CSS for GarageBol.

Designed for sunlight, greasy fingers and first-time smartphone users:
charcoal header, white cards on a light-grey canvas, safety-orange primary actions,
deep-green approvals, amber "needs inspection" warnings and 56px+ touch targets.
"""
from __future__ import annotations

import streamlit as st

CHARCOAL = "#1E2128"
ORANGE = "#FF5722"
ORANGE_HOVER = "#E64A19"
GREEN = "#1B5E20"
GREEN_BG = "#DCFCE7"
AMBER = "#B45309"
AMBER_BG = "#FEF3C7"
AMBER_BORDER = "#F59E0B"
RED = "#B91C1C"
RED_BG = "#FEE2E2"
BORDER = "#CBD5E1"
CANVAS = "#F3F4F6"

CSS = f"""
<style>
:root {{
  --gb-charcoal: {CHARCOAL}; --gb-orange: {ORANGE}; --gb-orange-hover: {ORANGE_HOVER};
  --gb-green: {GREEN}; --gb-green-bg: {GREEN_BG}; --gb-amber: {AMBER}; --gb-amber-bg: {AMBER_BG};
  --gb-amber-border: {AMBER_BORDER}; --gb-red: {RED}; --gb-red-bg: {RED_BG};
  --gb-border: {BORDER}; --gb-canvas: {CANVAS};
}}

/* ---------- canvas & chrome ---------- */
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
  background: var(--gb-canvas) !important; color: #111827;
  font-family: -apple-system, "Segoe UI", Roboto, "Noto Sans", "Noto Sans Devanagari", "Noto Sans Telugu", "Noto Sans Tamil", Arial, sans-serif;
}}
[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer,
[data-testid="stSidebar"], [data-testid="collapsedControl"], [data-testid="stSidebarCollapsedControl"] {{ display: none !important; }}
.block-container {{ padding: 1rem 2rem 4rem 2rem !important; max-width: 100% !important; width: 100% !important; }}
h1, h2, h3, h4 {{ color: var(--gb-charcoal) !important; font-weight: 800 !important; letter-spacing: -0.01em; }}
h3 {{ font-size: 1.25rem !important; margin: 1rem 0 0.4rem !important; padding: 0 !important; }}
p, label, li, span {{ font-size: 16px; }}
a {{ color: #0B5CAD; }}

/* ---------- header ---------- */
.gb-header {{
  background: var(--gb-charcoal); color: #FFFFFF; border-radius: 14px; padding: 14px 18px; margin-bottom: 12px;
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
}}
.gb-brand {{ font-size: 24px; font-weight: 800; color: #FFFFFF; line-height: 1.1; }}
.gb-brand small {{ display: block; font-size: 13px; font-weight: 500; color: #CBD5E1; margin-top: 2px; }}
.gb-pills {{ display: flex; flex-wrap: wrap; gap: 8px; }}
.gb-pill {{ border-radius: 999px; padding: 6px 12px; font-size: 14px; font-weight: 700; background: #FFFFFF; color: var(--gb-charcoal); }}
.gb-pill b {{ font-size: 16px; margin-left: 4px; }}
.gb-pill.amber {{ background: var(--gb-amber-bg); color: var(--gb-amber); border: 1px solid var(--gb-amber-border); }}
.gb-pill.blue {{ background: #DBEAFE; color: #1E40AF; }}
.gb-pill.green {{ background: var(--gb-green-bg); color: var(--gb-green); }}

/* ---------- navigation / tab pills (st.radio with keys starting "nav_") ---------- */
div[class*="st-key-nav_"] div[role="radiogroup"] {{ display: flex; flex-wrap: wrap; gap: 8px; }}
div[class*="st-key-nav_"] label[data-baseweb="radio"] {{
  background: #FFFFFF; border: 2px solid var(--gb-border); border-radius: 10px; padding: 0 14px; margin: 0;
  min-height: 56px; display: flex; align-items: center; cursor: pointer; flex: 1 1 auto; justify-content: center;
}}
div[class*="st-key-nav_"] label[data-baseweb="radio"] > div:first-child {{ display: none !important; }}
div[class*="st-key-nav_"] label[data-baseweb="radio"] p {{ font-weight: 700; font-size: 16px; margin: 0; color: var(--gb-charcoal); text-align: center; }}
div[class*="st-key-nav_"] label[data-baseweb="radio"]:has(input:checked) {{ background: var(--gb-charcoal); border-color: var(--gb-charcoal); }}
div[class*="st-key-nav_"] label[data-baseweb="radio"]:has(input:checked) p {{ color: #FFFFFF; }}

/* ---------- buttons: 56px touch targets everywhere ---------- */
div.stButton > button, div.stFormSubmitButton > button, div.stDownloadButton > button, .gb-btn {{
  min-height: 56px !important; font-size: 16px !important; font-weight: 700 !important;
  border-radius: 10px !important; width: 100%; line-height: 1.2; padding: 8px 14px !important;
}}
div.stButton > button p, div.stFormSubmitButton > button p {{ font-size: 16px !important; font-weight: 700 !important; margin: 0; color: inherit !important; }}
div.stButton > button[kind="secondary"], div.stFormSubmitButton > button[kind="secondary"],
div.stButton > button[data-testid="stBaseButton-secondary"], div.stFormSubmitButton > button[data-testid="stBaseButton-secondaryFormSubmit"] {{
  background: #FFFFFF !important; color: var(--gb-charcoal) !important; border: 2px solid var(--gb-charcoal) !important;
}}
div.stButton > button[kind="primary"], div.stFormSubmitButton > button[kind="primary"],
div.stButton > button[data-testid="stBaseButton-primary"], div.stFormSubmitButton > button[data-testid="stBaseButton-primaryFormSubmit"] {{
  background: var(--gb-orange) !important; color: #FFFFFF !important; border: 2px solid var(--gb-orange) !important;
}}
div.stButton > button[kind="primary"]:hover, div.stFormSubmitButton > button[kind="primary"]:hover,
div.stButton > button[data-testid="stBaseButton-primary"]:hover, div.stFormSubmitButton > button[data-testid="stBaseButton-primaryFormSubmit"]:hover {{
  background: var(--gb-orange-hover) !important; border-color: var(--gb-orange-hover) !important;
}}
div.stButton > button[kind="secondary"]:hover {{ background: #E5E7EB !important; }}
div.stButton > button:disabled {{ opacity: 0.45 !important; }}
/* approve = deep green, reject = red (widget keys start with approve_ / reject_) */
div[class*="st-key-approve_"] button {{ background: var(--gb-green) !important; border: 2px solid var(--gb-green) !important; color: #FFFFFF !important; }}
div[class*="st-key-approve_"] button:hover {{ background: #144A18 !important; }}
div[class*="st-key-reject_"] button {{ background: var(--gb-red) !important; border: 2px solid var(--gb-red) !important; color: #FFFFFF !important; }}
div[class*="st-key-reject_"] button:hover {{ background: #991B1B !important; }}
/* quick-price chips stay in one row even on phones */
div[class*="st-key-chips_"] div[data-testid="stHorizontalBlock"] {{ flex-wrap: nowrap !important; gap: 8px !important; }}
div[class*="st-key-chips_"] div[data-testid="stHorizontalBlock"] > div {{ min-width: 0 !important; flex: 1 1 0 !important; width: auto !important; }}
div[class*="st-key-chips_"] button {{ background: #FFFFFF !important; color: var(--gb-amber) !important; border: 2px solid var(--gb-amber-border) !important; font-size: 18px !important; }}
div[class*="st-key-chips_"] button:hover {{ background: var(--gb-amber-bg) !important; }}

/* ---------- inputs ---------- */
input, textarea, select, div[data-baseweb="select"] > div {{ font-size: 16px !important; }}
div[data-baseweb="input"], div[data-baseweb="textarea"], div[data-baseweb="select"] > div {{ border-radius: 10px !important; background: #FFFFFF !important; }}
div[data-baseweb="input"] input {{ min-height: 44px; }}
div[data-testid="stCheckbox"] label {{ min-height: 44px; align-items: center; }}
div[data-testid="stCheckbox"] p {{ font-weight: 600; }}

/* ---------- cards ---------- */
div[data-testid="stVerticalBlockBorderWrapper"] {{
  background: #FFFFFF; border: 1px solid var(--gb-border) !important; border-radius: 14px !important; padding: 6px 4px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05);
}}
.gb-kpi-grid {{
  display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin: 8px 0 14px 0;
}}
.gb-kpi {{
  background: #FFFFFF; border: 1px solid var(--gb-border); border-radius: 12px; padding: 12px 14px;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
}}
.gb-kpi-label {{ font-size: 12px; font-weight: 700; color: #64748B; text-transform: uppercase; letter-spacing: 0.04em; }}
.gb-kpi-val {{ font-size: 22px; font-weight: 800; color: var(--gb-charcoal); margin-top: 4px; }}
.gb-slot-bar {{
  display: flex; flex-wrap: wrap; gap: 8px; background: #F8FAFC; border: 1px solid #CBD5E1;
  border-radius: 12px; padding: 10px 12px; margin: 8px 0;
}}
.gb-slot-chip {{
  background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 999px; padding: 4px 12px;
  font-size: 14px; font-weight: 600; color: #1E2128;
}}
.wa-in {{
  background: #FFFFFF; color: #111B21; border-radius: 12px 4px 12px 12px; padding: 10px 12px;
  font-size: 15px; line-height: 1.45; box-shadow: 0 1px 1px rgba(0,0,0,0.14);
  margin: 6px 0 6px 24px; border: 1px solid #E2E8F0;
}}
.wa-out {{
  background: #DCF8C6; color: #111B21; border-radius: 4px 12px 12px 12px; padding: 10px 12px;
  font-size: 15px; line-height: 1.45; box-shadow: 0 1px 1px rgba(0,0,0,0.14);
  margin: 6px 24px 6px 0;
}}
@media (max-width: 768px) {{
  .gb-kpi-grid {{ grid-template-columns: repeat(2, 1fr); }}
}}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.gb-amber-marker) {{ background: var(--gb-amber-bg); border: 2px solid var(--gb-amber-border) !important; }}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.gb-green-marker) {{ background: #F0FDF4; border: 2px solid #86EFAC !important; }}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.gb-red-marker) {{ background: #FEF2F2; border: 2px solid #FCA5A5 !important; }}
.gb-card-title {{ font-size: 18px; font-weight: 800; color: var(--gb-charcoal); line-height: 1.25; }}
.gb-meta {{ color: #475569; font-size: 14px; margin-top: 4px; line-height: 1.5; }}
.gb-amount {{ font-size: 26px; font-weight: 800; color: var(--gb-charcoal); }}
.gb-amount small {{ font-size: 13px; font-weight: 600; color: #475569; margin-left: 6px; }}
.gb-row {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 6px; }}

/* number plate badge */
.gb-plate {{
  display: inline-block; background: #FFD84D; color: #111827; border: 2px solid #111827; border-radius: 6px;
  padding: 2px 10px; font-weight: 800; font-size: 16px; letter-spacing: 0.08em; font-family: "Courier New", monospace;
}}
/* badges */
.gb-badge {{ display: inline-block; border-radius: 999px; padding: 3px 10px; font-size: 13px; font-weight: 700; border: 1px solid transparent; white-space: nowrap; }}
.gb-badge-green {{ background: var(--gb-green-bg); color: var(--gb-green); border-color: #86EFAC; }}
.gb-badge-amber {{ background: var(--gb-amber-bg); color: var(--gb-amber); border-color: var(--gb-amber-border); }}
.gb-badge-red {{ background: var(--gb-red-bg); color: var(--gb-red); border-color: #FCA5A5; }}
.gb-badge-blue {{ background: #DBEAFE; color: #1E40AF; border-color: #93C5FD; }}
.gb-badge-grey {{ background: #E5E7EB; color: #374151; border-color: var(--gb-border); }}

/* banners */
.gb-banner {{ border-radius: 12px; padding: 12px 14px; margin: 8px 0; font-size: 15px; line-height: 1.45; border: 2px solid; }}
.gb-banner b {{ font-weight: 800; }}
.gb-banner-amber {{ background: var(--gb-amber-bg); color: #78350F; border-color: var(--gb-amber-border); }}
.gb-banner-green {{ background: var(--gb-green-bg); color: var(--gb-green); border-color: #86EFAC; }}
.gb-banner-red {{ background: var(--gb-red-bg); color: #7F1D1D; border-color: #FCA5A5; }}
.gb-banner-blue {{ background: #DBEAFE; color: #1E3A8A; border-color: #93C5FD; }}

/* itemised bill */
table.gb-bill {{ width: 100%; border-collapse: collapse; font-size: 15px; }}
table.gb-bill th {{ text-align: left; font-size: 13px; color: #475569; border-bottom: 2px solid var(--gb-border); padding: 6px 4px; }}
table.gb-bill td {{ padding: 8px 4px; border-bottom: 1px solid #E5E7EB; vertical-align: top; }}
table.gb-bill td.num, table.gb-bill th.num {{ text-align: right; white-space: nowrap; font-weight: 700; }}
table.gb-bill tr.total td {{ border-top: 2px solid var(--gb-charcoal); border-bottom: none; font-size: 17px; font-weight: 800; }}
table.gb-bill .skipped {{ text-decoration: line-through; color: #6B7280; }}
.gb-table-wrap {{ overflow-x: auto; max-width: 100%; }}

/* WhatsApp preview */
.wa-wrap {{ background: #E5DDD5; border-radius: 14px; padding: 14px; }}
.wa-head {{ font-size: 13px; color: #075E54; font-weight: 700; margin-bottom: 8px; }}
.wa-bubble {{
  background: #DCF8C6; color: #111B21; border-radius: 4px 12px 12px 12px; padding: 10px 12px; font-size: 15px; line-height: 1.5;
  box-shadow: 0 1px 1px rgba(0,0,0,0.18); word-wrap: break-word; overflow-wrap: anywhere;
}}
.wa-time {{ text-align: right; font-size: 11px; color: #667781; margin-top: 4px; }}
a.gb-btn-link {{
  display: flex; align-items: center; justify-content: center; text-align: center; text-decoration: none;
  min-height: 56px; border-radius: 10px; font-size: 16px; font-weight: 700; color: #FFFFFF !important;
  background: var(--gb-orange); border: 2px solid var(--gb-orange); padding: 8px 14px; margin: 6px 0;
}}
a.gb-btn-link:hover {{ background: var(--gb-orange-hover); }}
a.gb-btn-link.green {{ background: #128C7E; border-color: #128C7E; }}

/* ---------- mobile ---------- */
@media (max-width: 768px) {{
  .block-container {{ padding: 0.5rem 0.6rem 5rem 0.6rem !important; }}
  div[data-testid="stHorizontalBlock"] {{ flex-wrap: wrap !important; gap: 0.5rem !important; }}
  div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"], div[data-testid="stHorizontalBlock"] > div[data-testid="column"] {{
    min-width: 100% !important; flex: 1 1 100% !important; width: 100% !important;
  }}
  div[class*="st-key-chips_"] div[data-testid="stHorizontalBlock"] {{ flex-wrap: nowrap !important; }}
  div[class*="st-key-chips_"] div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"],
  div[class*="st-key-chips_"] div[data-testid="stHorizontalBlock"] > div[data-testid="column"] {{ min-width: 0 !important; flex: 1 1 0 !important; width: auto !important; }}
  .gb-brand {{ font-size: 21px; }}
  .gb-amount {{ font-size: 23px; }}
  div[class*="st-key-nav_"] label[data-baseweb="radio"] {{ padding: 0 8px; }}
}}
</style>
"""


def inject_css() -> None:
    """Inject the GarageBol design system (call once per script run)."""
    st.markdown(CSS, unsafe_allow_html=True)
