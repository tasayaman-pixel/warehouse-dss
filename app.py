import hashlib
import hmac
import json
import random
import re
import time

import google.generativeai as genai
import numpy as np
import pandas as pd
import plotly.express as px
import simpy
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="DockWise — 3PL Dock Intelligence", page_icon="🚚", layout="wide")

RESOURCE_KEYS = ("num_bays", "num_teams", "num_forklifts", "num_workers")
REMEMBER_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 hari


def secret(key, default=""):
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


def _auth_signing_key() -> bytes:
    raw = str(secret("AUTH_SECRET", "dockwise-local-dev-secret"))
    return raw.encode("utf-8")


def make_remember_token(username: str, exp_ts: int) -> str:
    payload = f"{username}:{exp_ts}"
    sig = hmac.new(_auth_signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{username}.{exp_ts}.{sig}"


def verify_remember_token(token: str) -> str | None:
    if not token or token.count(".") != 2:
        return None
    username, exp_str, sig = token.split(".")
    try:
        exp_ts = int(exp_str)
    except ValueError:
        return None
    if exp_ts < int(time.time()):
        return None
    expected_user = str(secret("APP_USER", "manager"))
    if not hmac.compare_digest(username, expected_user):
        return None
    expected_token = make_remember_token(username, exp_ts)
    if not hmac.compare_digest(token, expected_token):
        return None
    return username


def logout():
    st.session_state.clear()
    st.query_params.clear()
    st.rerun()


def fmt_rp(val: float) -> str:
    return "Rp " + f"{int(round(val)):,}".replace(",", ".")


# ---------- EXECUTIVE TELEMETRY UI (DETEKSI TEMA STREAMLIT OTOMATIS) ----------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"] {
    font-family: 'Plus Jakarta Sans', sans-serif;
}

[data-testid="stSidebar"], [data-testid="collapsedControl"] {
    display: none !important;
}

@keyframes fadeSlideUp {
    from { opacity: 0; transform: translateY(10px); }
    to { opacity: 1; transform: translateY(0); }
}

@keyframes pulseDot {
    0%, 100% { transform: scale(1); opacity: 1; }
    50% { transform: scale(1.35); opacity: 0.55; }
}

@keyframes sheen {
    0% { transform: translateX(-120%) rotate(18deg); }
    100% { transform: translateX(260%) rotate(18deg); }
}

.hero {
    background: linear-gradient(125deg, #0F172A 0%, #1D4ED8 52%, #0284C7 100%);
    color: #FFFFFF;
    padding: 26px 32px;
    border-radius: 20px;
    box-shadow: 0 18px 40px -15px rgba(15, 23, 42, 0.35);
    position: relative;
    overflow: hidden;
    animation: fadeSlideUp 0.45s ease-out;
}
.hero::before {
    content: "";
    position: absolute;
    top: -40%;
    left: -30%;
    width: 34%;
    height: 200%;
    background: linear-gradient(90deg, transparent, rgba(255,255,255,0.14), transparent);
    animation: sheen 6.5s ease-in-out infinite;
}
.hero-top {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 8px;
}
.live-pill {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: rgba(255,255,255,0.14);
    border: 1px solid rgba(255,255,255,0.22);
    padding: 4px 12px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.3px;
    color: #FFFFFF;
}
.live-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #34D399;
    animation: pulseDot 1.8s infinite;
}
.hero h1 {
    color: #FFFFFF !important;
    margin: 0;
    font-size: 32px;
    font-weight: 800;
    letter-spacing: -0.6px;
}
.hero p {
    margin: 6px 0 0;
    color: #DBEAFE !important;
    font-size: 15px;
}

.panel, .glossary-card, .scenario-card, .rank-card, .chart-note, [data-testid="stMetric"], .dock-tbl-wrap {
    animation: fadeSlideUp 0.42s ease-out;
}
.panel {
    border-radius: 18px;
    padding: 20px 24px;
    margin-bottom: 16px;
}
.panel-title { font-size: 17px; font-weight: 800; margin-bottom: 4px; }
.panel-sub { font-size: 13.5px; margin-bottom: 12px; }

.glossary-card {
    border-radius: 18px;
    padding: 22px 26px;
    margin-top: 18px;
}
.glossary-head { font-size: 18px; font-weight: 800; margin-bottom: 4px; }
.glossary-sub { font-size: 13.5px; margin-bottom: 16px; }
.glossary-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
    gap: 14px;
}
.glossary-item {
    border-left: 4px solid #2563EB;
    border-radius: 12px;
    padding: 13px 15px;
}
.glossary-item b { display: block; font-size: 14px; margin-bottom: 4px; }
.glossary-item span { font-size: 13.2px; line-height: 1.55; display: block; }

.scenario-card {
    border-left: 6px solid #2563EB;
    border-radius: 18px;
    padding: 24px 28px;
    margin-bottom: 18px;
    transition: transform 0.22s ease, box-shadow 0.22s ease;
}
.scenario-card:hover { transform: translateY(-3px); }
.scenario-title { font-size: 21px; font-weight: 800; margin-bottom: 8px; }
.scenario-desc { font-size: 15.5px; line-height: 1.65; margin-bottom: 16px; }
.badge-row { display: flex; flex-wrap: wrap; gap: 10px; }
.badge { padding: 7px 14px; border-radius: 10px; font-size: 13.5px; font-weight: 700; }
.b-bay { background: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; }
.b-team { background: #ECFDF5; color: #047857; border: 1px solid #A7F3D0; }
.b-fork { background: #FFFBEB; color: #B45309; border: 1px solid #FDE68A; }
.b-work { background: #F5F3FF; color: #6D28D9; border: 1px solid #DDD6FE; }

.rank-card { border-radius: 16px; padding: 20px 22px; height: 100%; }
.rank-tag {
    display: inline-block;
    font-size: 12px;
    font-weight: 800;
    padding: 4px 10px;
    border-radius: 999px;
    margin-bottom: 10px;
}
.rank-name { font-size: 18px; font-weight: 800; margin-bottom: 6px; }
.rank-meta { font-size: 14px; line-height: 1.55; }

.chart-note {
    border-left: 4px solid #0284C7;
    border-radius: 0 12px 12px 0;
    padding: 13px 16px;
    margin-top: -6px;
    margin-bottom: 18px;
    font-size: 14px;
    line-height: 1.6;
}

.dock-tbl-wrap {
    border-radius: 16px;
    overflow-x: auto;
    border: 1px solid #DCE5F0;
    background: #FFFFFF;
    box-shadow: 0 10px 24px -16px rgba(15, 23, 42, 0.18);
    margin: 10px 0 14px;
}
.dock-tbl {
    width: 100%;
    border-collapse: collapse;
    font-size: 13.5px;
    font-variant-numeric: tabular-nums;
}
.dock-tbl thead th {
    background: #F1F5F9;
    color: #334155;
    font-weight: 800;
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    padding: 12px 14px;
    border-bottom: 1px solid #CBD5E1;
    white-space: nowrap;
    text-align: left;
}
.dock-tbl thead th.num { text-align: right; }
.dock-tbl thead th.center { text-align: center; }
.dock-tbl tbody td {
    padding: 12px 14px;
    border-bottom: 1px solid #E2E8F0;
    color: #0F172A;
    white-space: nowrap;
}
.dock-tbl tbody tr:last-child td { border-bottom: none; }
.dock-tbl tbody tr:hover { background: #F8FAFC; }
.dock-tbl tbody tr.best-row { background: rgba(16, 185, 129, 0.08); }
.dock-tbl td.num { text-align: right; }
.dock-tbl td.center { text-align: center; }
.tbl-tag-best {
    margin-left: 6px;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 800;
    background: #ECFDF5;
    color: #047857;
    border: 1px solid #A7F3D0;
}
.tbl-pill {
    display: inline-block;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 11.5px;
    font-weight: 800;
}
.pill-bad { background: #FEF2F2; color: #B91C1C; border: 1px solid #FECACA; }
.pill-warn { background: #FFFBEB; color: #B45309; border: 1px solid #FDE68A; }
.pill-ok { background: #ECFDF5; color: #047857; border: 1px solid #A7F3D0; }

[data-testid="stMetric"] {
    border-top: 4px solid #2563EB;
    border-radius: 16px;
    padding: 16px 18px;
    transition: transform 0.2s ease;
}
[data-testid="stMetric"]:hover { transform: translateY(-2px); }
[data-testid="stMetricLabel"] { font-weight: 700 !important; font-size: 12.5px !important; }
[data-testid="stMetricValue"] { font-weight: 800 !important; font-size: 24px !important; }

.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {
    border-radius: 12px !important;
    font-weight: 700 !important;
    min-height: 44px;
    transition: transform 0.18s ease, box-shadow 0.18s ease;
}
.stButton > button[kind="primary"], [data-testid="stFormSubmitButton"] > button[kind="primary"] {
    background: linear-gradient(135deg, #2563EB 0%, #0284C7 100%) !important;
    color: #FFFFFF !important;
    border: none;
    box-shadow: 0 8px 20px -8px rgba(37, 99, 235, 0.55);
}

.stTabs [data-baseweb="tab-list"] {
    gap: 8px;
    padding: 7px;
    border-radius: 14px;
    margin-bottom: 16px;
}
.stTabs [data-baseweb="tab"] {
    border-radius: 10px;
    font-weight: 700;
    font-size: 14px;
    padding: 10px 18px;
}

/* Light mode (default & saat data-dockwise-theme="light") */
.stApp,
.stApp[data-dockwise-theme="light"],
.stApp[data-dockwise-theme="light"] [data-testid="stAppViewContainer"] {
    background:
        radial-gradient(circle at 10% 0%, rgba(14, 165, 233, 0.12), transparent 36%),
        radial-gradient(circle at 92% 8%, rgba(245, 158, 11, 0.11), transparent 34%),
        linear-gradient(180deg, #F4F7FB 0%, #EEF4FA 100%) !important;
    color: #0F172A !important;
}
.stApp .panel, .stApp .glossary-card, .stApp .scenario-card, .stApp .rank-card, .stApp [data-testid="stMetric"],
.stApp[data-dockwise-theme="light"] .panel,
.stApp[data-dockwise-theme="light"] .glossary-card,
.stApp[data-dockwise-theme="light"] .scenario-card,
.stApp[data-dockwise-theme="light"] .rank-card,
.stApp[data-dockwise-theme="light"] [data-testid="stMetric"] {
    background: #FFFFFF !important;
    border: 1px solid #DCE5F0 !important;
    color: #0F172A !important;
    box-shadow: 0 10px 24px -16px rgba(15, 23, 42, 0.18);
}
.stApp .panel-title, .stApp .scenario-title, .stApp .rank-name, .stApp .glossary-head, .stApp .glossary-item b, .stApp [data-testid="stMetricValue"] {
    color: #0F172A !important;
}
.stApp .panel-sub, .stApp .scenario-desc, .stApp .rank-meta, .stApp .glossary-sub, .stApp .glossary-item span, .stApp [data-testid="stMetricLabel"] {
    color: #475569 !important;
}
.stApp .glossary-item, .stApp .chart-note {
    background: #F8FAFC !important;
    border-color: #E2E8F0 !important;
    color: #334155 !important;
}
.stApp .stTabs [data-baseweb="tab-list"] { background: #FFFFFF !important; border: 1px solid #DCE5F0 !important; }
.stApp .stTabs [data-baseweb="tab"] { color: #475569 !important; }
.stApp .stTabs [aria-selected="true"] { background: #EFF6FF !important; color: #1D4ED8 !important; }

/* Dark mode (saat terdeteksi dari Streamlit DOM) */
.stApp[data-dockwise-theme="dark"],
.stApp[data-dockwise-theme="dark"] [data-testid="stAppViewContainer"] {
    background:
        radial-gradient(circle at 10% 0%, rgba(14, 165, 233, 0.18), transparent 36%),
        radial-gradient(circle at 92% 8%, rgba(245, 158, 11, 0.12), transparent 34%),
        linear-gradient(180deg, #070D19 0%, #0F172A 100%) !important;
    color: #F1F5F9 !important;
}
.stApp[data-dockwise-theme="dark"] .panel,
.stApp[data-dockwise-theme="dark"] .glossary-card,
.stApp[data-dockwise-theme="dark"] .scenario-card,
.stApp[data-dockwise-theme="dark"] .rank-card,
.stApp[data-dockwise-theme="dark"] [data-testid="stMetric"] {
    background: #1E293B !important;
    border: 1px solid #334155 !important;
    color: #F8FAFC !important;
    box-shadow: 0 12px 28px -16px rgba(0, 0, 0, 0.65);
}
.stApp[data-dockwise-theme="dark"] .panel-title,
.stApp[data-dockwise-theme="dark"] .scenario-title,
.stApp[data-dockwise-theme="dark"] .rank-name,
.stApp[data-dockwise-theme="dark"] .glossary-head,
.stApp[data-dockwise-theme="dark"] .glossary-item b,
.stApp[data-dockwise-theme="dark"] [data-testid="stMetricValue"],
.stApp[data-dockwise-theme="dark"] h1,
.stApp[data-dockwise-theme="dark"] h2,
.stApp[data-dockwise-theme="dark"] h3,
.stApp[data-dockwise-theme="dark"] h4 {
    color: #F8FAFC !important;
}
.stApp[data-dockwise-theme="dark"] .panel-sub,
.stApp[data-dockwise-theme="dark"] .scenario-desc,
.stApp[data-dockwise-theme="dark"] .rank-meta,
.stApp[data-dockwise-theme="dark"] .glossary-sub,
.stApp[data-dockwise-theme="dark"] .glossary-item span,
.stApp[data-dockwise-theme="dark"] [data-testid="stMetricLabel"],
.stApp[data-dockwise-theme="dark"] label,
.stApp[data-dockwise-theme="dark"] .stCaption {
    color: #CBD5E1 !important;
}
.stApp[data-dockwise-theme="dark"] .glossary-item,
.stApp[data-dockwise-theme="dark"] .chart-note {
    background: #0F172A !important;
    border-color: #334155 !important;
    color: #E2E8F0 !important;
}
.stApp[data-dockwise-theme="dark"] .dock-tbl-wrap {
    background: #1E293B !important;
    border-color: #334155 !important;
    box-shadow: 0 12px 28px -16px rgba(0, 0, 0, 0.65);
}
.stApp[data-dockwise-theme="dark"] .dock-tbl thead th {
    background: #0F172A !important;
    color: #CBD5E1 !important;
    border-bottom-color: #334155 !important;
}
.stApp[data-dockwise-theme="dark"] .dock-tbl tbody td {
    color: #F8FAFC !important;
    border-bottom-color: #334155 !important;
}
.stApp[data-dockwise-theme="dark"] .dock-tbl tbody tr:hover { background: rgba(148, 163, 184, 0.08); }
.stApp[data-dockwise-theme="dark"] .dock-tbl tbody tr.best-row { background: rgba(16, 185, 129, 0.14); }
.stApp[data-dockwise-theme="dark"] .stTabs [data-baseweb="tab-list"] {
    background: #1E293B !important;
    border: 1px solid #334155 !important;
}
.stApp[data-dockwise-theme="dark"] .stTabs [data-baseweb="tab"] { color: #CBD5E1 !important; }
.stApp[data-dockwise-theme="dark"] .stTabs [aria-selected="true"] {
    background: #1D4ED8 !important;
    color: #FFFFFF !important;
}
</style>
""", unsafe_allow_html=True)

components.html("""
<script>
(function() {
  const doc = window.parent.document;
  const app = doc.querySelector('.stApp');
  if (!app) return;

  function parseRGB(rgbStr) {
    const m = rgbStr && rgbStr.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/i);
    if (!m) return null;
    return [Number(m[1]), Number(m[2]), Number(m[3])];
  }

  function detectTheme() {
    const bodyBg = parseRGB(getComputedStyle(doc.body).backgroundColor);
    if (bodyBg) {
      const lum = 0.2126 * bodyBg[0] + 0.7152 * bodyBg[1] + 0.0722 * bodyBg[2];
      return lum < 110 ? 'dark' : 'light';
    }
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }

  function applyTheme() {
    app.setAttribute('data-dockwise-theme', detectTheme());
  }

  applyTheme();
  setTimeout(applyTheme, 200);
  const obs = new MutationObserver(applyTheme);
  obs.observe(doc.body, { attributes: true, attributeFilter: ['style', 'class'] });
  obs.observe(doc.documentElement, { attributes: true, attributeFilter: ['style', 'class'] });
  setInterval(applyTheme, 800);
})();
</script>
""", height=0)


def style_plotly(fig, height=380, barmode=None):
    kwargs = dict(
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        height=height,
    )
    if barmode:
        kwargs["barmode"] = barmode
    fig.update_layout(**kwargs)
    return fig


def hero(subtitle, show_logout=False):
    banner = (
        f'<div class="hero">'
        f'<div class="hero-top"><span class="live-pill"><span class="live-dot"></span>DES + AI Decision Engine</span></div>'
        f'<h1>🚚 DockWise</h1><p>{subtitle}</p></div>'
    )
    if not show_logout:
        st.markdown(banner, unsafe_allow_html=True)
        return
    col_h, col_btn = st.columns([6.8, 1.1], vertical_alignment="center")
    with col_h:
        st.markdown(banner, unsafe_allow_html=True)
    with col_btn:
        if st.button("Keluar", use_container_width=True):
            logout()


def build_bar_explanation(rows_data: list[dict]) -> str:
    baseline = rows_data[0]
    best = min(rows_data[1:], key=lambda r: r["Total"]) if len(rows_data) > 1 else baseline
    saving = baseline["Total"] - best["Total"]
    saving_pct = (saving / baseline["Total"] * 100) if baseline["Total"] > 0 else 0.0

    lines = [
        f"<b>Kondisi saat ini:</b> Total {fmt_rp(baseline['Total'])}/hari "
        f"(Demurrage {fmt_rp(baseline['Demurrage'])}, tunggu {baseline['Tunggu (mnt)']} mnt, luber {baseline['Luber (truk)']} truk)."
    ]
    for r in rows_data[1:]:
        lines.append(
            f"<b>{r['Skenario']}:</b> Total {fmt_rp(r['Total'])}/hari "
            f"(Demurrage {fmt_rp(r['Demurrage'])} + Tambahan {fmt_rp(r['Biaya tambahan'])} • "
            f"tunggu {r['Tunggu (mnt)']} mnt • luber {r['Luber (truk)']} truk)."
        )
    if len(rows_data) > 1 and saving > 0:
        lines.append(
            f"<b>Ringkasan:</b> Opsi paling hemat biaya harian adalah <b>{best['Skenario']}</b>, "
            f"menghemat sekitar <b>{fmt_rp(saving)}/hari ({saving_pct:.1f}%)</b> dibanding kondisi saat ini."
        )
    return "<br>• ".join(["<b>Penjelasan Grafik Batang (per Skenario):</b>"] + lines)


def build_donut_explanation(rows_data: list[dict]) -> str:
    parts = []
    for r in rows_data:
        tot = r["Demurrage"] + r["Biaya tambahan"]
        if tot <= 0:
            parts.append(f"<b>{r['Skenario']}:</b> tidak ada biaya.")
            continue
        dem_pct = r["Demurrage"] / tot * 100
        inv_pct = r["Biaya tambahan"] / tot * 100
        if dem_pct >= 70:
            status = "masih didominasi denda/demurrage"
        elif inv_pct >= 70:
            status = "sudah bergeser ke investasi kapasitas"
        else:
            status = "campuran seimbang antara denda dan investasi"
        parts.append(
            f"<b>{r['Skenario']}:</b> {dem_pct:.1f}% demurrage vs {inv_pct:.1f}% biaya tambahan ({status})."
        )
    return "<b>Penjelasan Grafik Donat (Struktur Risiko per Skenario):</b><br>• " + "<br>• ".join(parts)


def render_scenario_table(df_table: pd.DataFrame) -> None:
    min_total = df_table["Total"].min()
    rows_html = []

    for _, r in df_table.iterrows():
        is_best = r["Total"] == min_total
        row_cls = ' class="best-row"' if is_best else ""

        if r["Tunggu (mnt)"] > 60 or r["Luber (truk)"] > 10:
            status_badge = '<span class="tbl-pill pill-bad">Kritis</span>'
        elif r["Tunggu (mnt)"] > 20 or r["Luber (truk)"] > 2:
            status_badge = '<span class="tbl-pill pill-warn">Waspada</span>'
        else:
            status_badge = '<span class="tbl-pill pill-ok">Aman</span>'

        best_tag = ' <span class="tbl-tag-best">Termurah</span>' if is_best else ""

        rows_html.append(f"""
        <tr{row_cls}>
            <td class="col-name"><b>{r['Skenario']}</b>{best_tag}</td>
            <td class="num">{int(r['Bay'])}</td>
            <td class="num">{int(r['Tim'])}</td>
            <td class="num">{int(r['Forklift'])}</td>
            <td class="num">{int(r['Karyawan'])}</td>
            <td class="num">{r['Tunggu (mnt)']:.1f}</td>
            <td class="num">{r['Luber (truk)']:.1f}</td>
            <td class="num">{fmt_rp(r['Demurrage'])}</td>
            <td class="num">{fmt_rp(r['Biaya tambahan'])}</td>
            <td class="num"><b>{fmt_rp(r['Total'])}</b></td>
            <td class="center">{status_badge}</td>
        </tr>
        """)

    st.markdown(f"""
    <div class="dock-tbl-wrap">
        <table class="dock-tbl">
            <thead>
                <tr>
                    <th>Skenario</th>
                    <th class="num">Bay</th>
                    <th class="num">Tim</th>
                    <th class="num">Forklift</th>
                    <th class="num">Karyawan</th>
                    <th class="num">Tunggu (mnt)</th>
                    <th class="num">Luber</th>
                    <th class="num">Demurrage</th>
                    <th class="num">Biaya Tambahan</th>
                    <th class="num">Total / Hari</th>
                    <th class="center">Status</th>
                </tr>
            </thead>
            <tbody>
                {''.join(rows_html)}
            </tbody>
        </table>
    </div>
    """, unsafe_allow_html=True)


# Pulihkan sesi dari query param jika Remember Me aktif
if not st.session_state.get("login"):
    saved_token = st.query_params.get("rm", "")
    restored_user = verify_remember_token(saved_token)
    if restored_user:
        st.session_state["login"] = True
        st.session_state["auth_user"] = restored_user
        st.session_state["remembered"] = True

# ---------- LOGIN ----------
if not st.session_state.get("login"):
    hero("Masuk untuk mengoptimalkan antrean, spillback parkir & biaya loading dock 3PL")
    _, mid, _ = st.columns([1, 1.1, 1])
    with mid:
        st.markdown(
            '<div class="panel"><div class="panel-title">Login Manajer Operasional</div>'
            '<div class="panel-sub">Akses dashboard simulasi & rekomendasi investasi.</div></div>',
            unsafe_allow_html=True
        )
        with st.form("login_form"):
            user = st.text_input("Username", placeholder="manager")
            password = st.text_input("Password", type="password", placeholder="••••••••")
            remember_me = st.checkbox("Remember me (7 hari)", value=True)
            if st.form_submit_button("Masuk ke DockWise", type="primary", use_container_width=True):
                expected_user = str(secret("APP_USER", "manager"))
                expected_pass = str(secret("APP_PASSWORD", "gudang"))
                if user == expected_user and password == expected_pass:
                    st.session_state["login"] = True
                    st.session_state["auth_user"] = user
                    st.session_state["remembered"] = bool(remember_me)
                    if remember_me:
                        exp_ts = int(time.time()) + REMEMBER_TTL_SECONDS
                        st.query_params["rm"] = make_remember_token(user, exp_ts)
                    else:
                        st.query_params.pop("rm", None)
                    st.rerun()
                st.error("Username atau password salah.")
    st.stop()

hero("Sistem pendukung keputusan investasi resource loading dock berbasis simulasi & AI", show_logout=True)


# ---------- SIMULASI ----------
def simulate(p, n_rep=30, seed=42):
    horizon = 24 * 60
    peak_start = int(p.get("peak_start_hour", 7)) * 60
    peak_end = int(p.get("peak_end_hour", 10)) * 60
    if peak_end < peak_start:
        peak_start, peak_end = peak_end, peak_start
    park_cap = int(p.get("parking_cap", 5))
    num_workers = max(1, int(p.get("num_workers", 16)))

    baseline_workers_per_bay = max(1.0, num_workers / max(1, int(p["num_bays"])))
    worker_speed_factor = min(1.35, max(0.65, 0.75 + 0.08 * baseline_workers_per_bay))

    rows, queues, overflows = [], [], []
    for r in range(n_rep):
        rng = random.Random(seed + r)
        max_rate = p["arrival_rate"] * p["peak_factor"] / 60
        trucks, t = [], 0.0
        while True:
            t += rng.expovariate(max_rate)
            if t >= horizon:
                break
            is_peak = peak_start <= t < peak_end
            u = rng.random()
            if is_peak or u < 1 / p["peak_factor"]:
                eff_unload = max(1.0, p["unloading_time"] / worker_speed_factor)
                trucks.append({
                    "arrival": t,
                    "start": None,
                    "end": None,
                    "inspect": rng.expovariate(1 / p["inspection_time"]) if p["inspection_time"] else 0,
                    "unload": rng.expovariate(1 / eff_unload),
                })

        env = simpy.Environment()
        bays = simpy.Resource(env, int(p["num_bays"]))
        teams = simpy.Resource(env, int(p["num_teams"]))
        forks = simpy.Resource(env, int(p["num_forklifts"]))
        workers = simpy.Resource(env, num_workers)
        queue, overflow = [], []

        def truck(x):
            yield env.timeout(x["arrival"])
            with bays.request() as bay:
                yield bay
                yield env.timeout(x["inspect"])
                with workers.request() as worker:
                    yield worker
                    with teams.request() as team:
                        yield team
                        with forks.request() as fork:
                            yield fork
                            x["start"] = env.now
                            yield env.timeout(x["unload"])
                            x["end"] = env.now

        def monitor():
            while True:
                q_len = len(bays.queue) + len(workers.queue) + len(teams.queue) + len(forks.queue)
                queue.append(q_len)
                overflow.append(max(0, q_len - park_cap))
                yield env.timeout(30)

        for x in trucks:
            env.process(truck(x))
        env.process(monitor())
        env.run(until=horizon)

        stay = [(x["end"] if x["end"] is not None else horizon) - x["arrival"] for x in trucks]
        wait = [
            max(0, s - x["unload"] - x["inspect"]) if x["end"] is not None else s
            for s, x in zip(stay, trucks)
        ]
        rows.append((
            len(trucks),
            sum(x["end"] is not None for x in trucks),
            np.mean(wait) if wait else 0,
            max(wait, default=0),
            sum(max(0, s - p["free_time"]) for s in stay) / 60
        ))
        queues.append(queue)
        overflows.append(overflow)

    arrived, served, avg_wait, max_wait, excess = np.mean(rows, axis=0)
    mean_overflow = np.mean(overflows, axis=0)
    return {
        "arrived": arrived,
        "served": served,
        "avg_wait": avg_wait,
        "max_wait": max_wait,
        "demurrage": excess * p["demurrage_rate"],
        "queue": np.mean(queues, axis=0),
        "max_overflow": float(np.max(mean_overflow)),
        "overflow_pct": float(np.mean(mean_overflow > 0) * 100),
    }


# ---------- AI ----------
def ai_scenarios(p, base):
    key = secret("GEMINI_API_KEY")
    if not key:
        raise ValueError("GEMINI_API_KEY belum dikonfigurasi di Streamlit Secrets.")
    genai.configure(api_key=key)
    prompt = f"""Kamu analis operasional loading dock gudang 3PL.
Kondisi: {json.dumps(p)}
Rata-rata tunggu {base['avg_wait']:.1f} menit, denda Rp {base['demurrage']:,.0f} per hari,
maksimal truk meluber di luar kapasitas parkir ({p['parking_cap']} truk): {base['max_overflow']:.1f} truk.
Satuan waktu dalam menit, arrival_rate dalam truk/jam, jam sibuk pukul {p['peak_start_hour']:02d}.00-{p['peak_end_hour']:02d}.00.
Pertimbangkan juga bahwa menambah bay/forklift tanpa menambah karyawan (num_workers) sering kurang optimal.
Beri 3 skenario penambahan resource yang berbeda (hemat biaya, seimbang/optimal, dan kapasitas maksimal). Jawab JSON murni:
{{"scenarios":[{{"name":"...","num_bays":1,"num_teams":1,"num_forklifts":1,"num_workers":16,"rationale":"..."}}]}}"""
    last_err = None
    text = None
    for model_name in ("gemini-2.5-flash", "gemini-2.0-flash", "models/gemini-3.5-flash"):
        try:
            text = genai.GenerativeModel(model_name).generate_content(prompt).text
            break
        except Exception as err:
            last_err = err
    if text is None:
        raise RuntimeError(f"Gagal memanggil model Gemini: {last_err}")
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("Respons AI tidak memuat JSON yang valid.")
    data = json.loads(match.group(0))["scenarios"]
    for sc in data:
        for k in RESOURCE_KEYS:
            sc[k] = max(int(p[k]), int(sc.get(k, p[k])))
    return data


if "params" not in st.session_state:
    st.session_state["params"] = {
        "arrival_rate": 8.0,
        "peak_start_hour": 7,
        "peak_end_hour": 10,
        "peak_factor": 1.5,
        "parking_cap": 5,
        "free_time": 60,
        "demurrage_rate": 150000,
        "inspection_time": 10.0,
        "unloading_time": 25.0,
        "num_bays": 2,
        "num_teams": 2,
        "num_forklifts": 3,
        "num_workers": 16,
    }
    st.session_state["costs"] = {
        "num_bays": 250000,
        "num_teams": 400000,
        "num_forklifts": 150000,
        "num_workers": 120000,
    }
    st.session_state["base"] = simulate(st.session_state["params"])
    st.session_state["param_saved"] = False

tabs = st.tabs(["⚙️ 1. Parameter", "📊 2. Hasil Simulasi", "✨ 3. Skenario AI", "🏆 4. Keputusan"])

# ---------- TAB 1 ----------
with tabs[0]:
    st.subheader("Atur Kondisi Operasional Loading Dock")
    st.caption("Isi parameter di bawah lalu klik **Simpan & Jalankan Simulasi** agar perubahan terbaca.")

    p_curr = st.session_state["params"]
    c_curr = st.session_state["costs"]
    default_peak_pct = min(400, max(0, int(round((p_curr["peak_factor"] - 1.0) * 100))))

    with st.form("param_form"):
        a, b, c = st.columns(3)
        with a:
            st.markdown('<div class="panel"><div class="panel-title">🚛 Kedatangan & Area Parkir</div><div class="panel-sub">Jam sibuk, batas parkir & masa tenggang</div></div>', unsafe_allow_html=True)
            arrival = st.number_input("Rata-rata kedatangan (truk/jam)", 1.0, 50.0, float(p_curr["arrival_rate"]))
            peak_range = st.slider(
                "Rentang jam sibuk (WIB)", 0, 23,
                value=(int(p_curr["peak_start_hour"]), int(p_curr["peak_end_hour"])),
                help="Jam ketika truk paling sering menumpuk."
            )
            peak_pct = st.slider(
                "Kenaikan truk saat jam sibuk (%)", 0, 400, value=default_peak_pct, step=10,
                help="Rentang 0–400% (0% = datar, 100% = 2x lipat, 400% = 5x lipat saat jam sibuk)."
            )
            parking_cap = st.number_input("Kapasitas area parkir antrean (truk)", 1, 50, int(p_curr["parking_cap"]))
            free = st.number_input(
                "Waktu bebas denda / grace period (menit)", 0, 480, int(p_curr["free_time"]),
                help="Masa keringanan/toleransi waktu truk berada di area sebelum mulai kena denda."
            )
            rate = st.number_input("Tarif demurrage (Rp/jam/truk)", 0, value=int(p_curr["demurrage_rate"]), step=10000)

        with b:
            st.markdown('<div class="panel"><div class="panel-title">⏱️ Proses, Karyawan & Kapasitas</div><div class="panel-sub">Durasi layanan, SDM & fasilitas aktif</div></div>', unsafe_allow_html=True)
            inspect = st.number_input("Cek dokumen & inspeksi (menit)", 0.0, 120.0, float(p_curr["inspection_time"]))
            unload = st.number_input("Waktu bongkar muat (menit)", 5.0, 180.0, float(p_curr["unloading_time"]))
            bays = st.number_input("Jumlah loading bay", 1, 30, int(p_curr["num_bays"]))
            teams = st.number_input("Jumlah tim bongkar", 1, 30, int(p_curr["num_teams"]))
            forks = st.number_input("Jumlah forklift", 1, 30, int(p_curr["num_forklifts"]))
            workers = st.number_input(
                "Jumlah karyawan / tenaga kerja", 1, 120, int(p_curr["num_workers"]),
                help="Operator/tenaga kerja bongkar muat. Menambah bay atau forklift tanpa karyawan berisiko kurang optimal."
            )

        with c:
            st.markdown('<div class="panel"><div class="panel-title">💰 Biaya Tambahan per Unit / Hari</div><div class="panel-sub">Biaya sewa/upah ekstra jika menambah 1 unit</div></div>', unsafe_allow_html=True)
            st.info("Dipakai menghitung investasi tambahan harian saat skenario AI menambah bay, tim, forklift, atau karyawan.")
            cost_bay = st.number_input("Biaya sewa 1 loading bay (Rp/hari)", 0, value=int(c_curr["num_bays"]), step=50000)
            cost_team = st.number_input("Upah 1 tim bongkar (Rp/hari)", 0, value=int(c_curr["num_teams"]), step=50000)
            cost_fork = st.number_input("Biaya sewa 1 forklift (Rp/hari)", 0, value=int(c_curr["num_forklifts"]), step=50000)
            cost_worker = st.number_input("Upah 1 karyawan tambahan (Rp/hari)", 0, value=int(c_curr["num_workers"]), step=25000)

        submitted = st.form_submit_button("Simpan & Jalankan Simulasi", type="primary", use_container_width=True)

    if submitted:
        new_p = {
            "arrival_rate": arrival,
            "peak_start_hour": peak_range[0],
            "peak_end_hour": peak_range[1],
            "peak_factor": 1.0 + (peak_pct / 100.0),
            "parking_cap": parking_cap,
            "free_time": free,
            "demurrage_rate": rate,
            "inspection_time": inspect,
            "unloading_time": unload,
            "num_bays": bays,
            "num_teams": teams,
            "num_forklifts": forks,
            "num_workers": workers,
        }
        new_costs = {
            "num_bays": cost_bay,
            "num_teams": cost_team,
            "num_forklifts": cost_fork,
            "num_workers": cost_worker,
        }
        with st.spinner("Menjalankan 30 replikasi simulasi 24 jam..."):
            st.session_state["params"] = new_p
            st.session_state["costs"] = new_costs
            st.session_state["base"] = simulate(new_p)
            st.session_state["param_saved"] = True
            st.session_state.pop("scenarios", None)

    if st.session_state.get("param_saved"):
        st.success("✅ Parameter berhasil dibaca dan simulasi selesai dijalankan. Buka tab **2. Hasil Simulasi**.")

    st.markdown("""
    <div class="glossary-card">
        <div class="glossary-head">📖 Penjelasan Singkat Tiap Parameter</div>
        <div class="glossary-sub">Panduan arti parameter input serta bagaimana perannya di dalam simulasi DockWise.</div>
        <div class="glossary-grid">
            <div class="glossary-item">
                <b>Rata-rata kedatangan (truk/jam)</b>
                <span>Laju kedatangan truk di kondisi normal. Dipakai membangkitkan waktu antar-kedatangan truk selama 24 jam.</span>
            </div>
            <div class="glossary-item">
                <b>Rentang jam sibuk (WIB)</b>
                <span>Jendela waktu ketika arus truk cenderung menumpuk (misal 07:00–10:00). Area ini juga ditandai di grafik Tab 2.</span>
            </div>
            <div class="glossary-item">
                <b>Kenaikan truk saat jam sibuk (%)</b>
                <span>Persentase lonjakan kedatangan saat jam sibuk dibanding hari biasa (0% = datar, 100% = 2x lipat, 400% = 5x lipat).</span>
            </div>
            <div class="glossary-item">
                <b>Kapasitas area parkir antrean (truk)</b>
                <span>Batas maksimal truk menunggu di dalam area gudang. Jika terlampaui, selisihnya dicatat sebagai luberan (<i>spillback</i>).</span>
            </div>
            <div class="glossary-item">
                <b>Waktu bebas denda / grace period (menit)</b>
                <span>Masa keringanan/toleransi truk berada di area sebelum denda dihitung. Kelebihan durasi di atas batas ini memicu <i>demurrage</i>.</span>
            </div>
            <div class="glossary-item">
                <b>Tarif demurrage (Rp/jam/truk)</b>
                <span>Estimasi denda keterlambatan per jam untuk setiap truk yang melewati waktu bebas denda.</span>
            </div>
            <div class="glossary-item">
                <b>Cek dokumen &amp; inspeksi (menit)</b>
                <span>Durasi verifikasi surat jalan dan pemeriksaan awal setelah truk masuk <i>bay</i> sebelum proses bongkar dimulai.</span>
            </div>
            <div class="glossary-item">
                <b>Waktu bongkar muat (menit)</b>
                <span>Durasi dasar pemindahan barang dari/ke truk. Di simulasi, durasi efektifnya ikut dipengaruhi rasio karyawan per <i>bay</i>.</span>
            </div>
            <div class="glossary-item">
                <b>Jumlah loading bay</b>
                <span>Jumlah pintu/titik sandar truk yang dapat dipakai bersamaan. Menjadi batas utama kapasitas fisik area bongkar.</span>
            </div>
            <div class="glossary-item">
                <b>Jumlah tim bongkar</b>
                <span>Jumlah regu kerja yang dialokasikan untuk proses bongkar muat di sistem antrean.</span>
            </div>
            <div class="glossary-item">
                <b>Jumlah forklift</b>
                <span>Jumlah unit alat angkut material yang tersedia untuk mendukung proses bongkar muat.</span>
            </div>
            <div class="glossary-item">
                <b>Jumlah karyawan / tenaga kerja</b>
                <span>Total SDM operasional di <i>pool</i> simulasi (bukan pembagian kaku per <i>bay</i> dan bukan pemisahan khusus petugas inspeksi).</span>
            </div>
            <div class="glossary-item">
                <b>Biaya tambahan per unit / hari</b>
                <span>Biaya sewa atau upah ekstra harian jika skenario AI menambah 1 bay, 1 tim, 1 forklift, atau 1 karyawan dari kondisi awal.</span>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

p = st.session_state["params"]
costs = st.session_state["costs"]
base = st.session_state["base"]

# ---------- TAB 2 ----------
with tabs[1]:
    st.subheader("Telemetri Antrean & Bottleneck (24 Jam)")
    st.caption(
        f"Rata-rata 30 replikasi • Jam sibuk **{p['peak_start_hour']:02d}:00–{p['peak_end_hour']:02d}:00** "
        f"(+{(p['peak_factor']-1)*100:.0f}%) • Batas parkir **{p['parking_cap']} truk** • Karyawan **{p['num_workers']} orang**."
    )

    m = st.columns(5)
    m[0].metric("Selesai / Datang", f"{base['served']:.0f} / {base['arrived']:.0f}")
    m[1].metric("Rata-rata Tunggu", f"{base['avg_wait']:.0f} mnt")
    m[2].metric("Tunggu Terlama", f"{base['max_wait']:.0f} mnt")
    m[3].metric("Puncak Meluber", f"{base['max_overflow']:.1f} truk")
    m[4].metric("Demurrage / Hari", fmt_rp(base["demurrage"]))

    hours = np.arange(len(base["queue"])) / 2
    fig = px.area(
        x=hours, y=base["queue"],
        labels={"x": "Jam Operasional (0–24)", "y": "Rata-rata Truk Mengantre"},
        title="Dinamika Antrean Truk & Ambang Batas Parkir"
    )
    fig.update_traces(line_color="#2563EB", fillcolor="rgba(37, 99, 235, 0.18)", line_width=3)
    fig.add_vrect(
        x0=p["peak_start_hour"], x1=p["peak_end_hour"],
        fillcolor="#F59E0B", opacity=0.18, line_width=0, annotation_text="Jam Sibuk"
    )
    fig.add_hline(
        y=p["parking_cap"], line_dash="dash", line_color="#EF4444", line_width=2,
        annotation_text=f"Batas Parkir ({p['parking_cap']} truk)", annotation_position="top right"
    )
    fig.update_layout(hovermode="x unified")
    style_plotly(fig, height=400)
    st.plotly_chart(fig, use_container_width=True)

    top = int(np.argmax(base["queue"]))
    load = {
        "Loading Bay": p["arrival_rate"] * (p["inspection_time"] + p["unloading_time"]) / 60 / p["num_bays"],
        "Tim Bongkar": p["arrival_rate"] * p["unloading_time"] / 60 / p["num_teams"],
        "Forklift": p["arrival_rate"] * p["unloading_time"] / 60 / p["num_forklifts"],
        "Karyawan": (p["arrival_rate"] * p["unloading_time"] / 60) / max(1, p["num_workers"] / 4),
    }
    worst = max(load, key=load.get)
    overflow_txt = (
        f"Meluber **{base['max_overflow']:.1f} truk** di luar area parkir ({base['overflow_pct']:.0f}% waktu)."
        if base["max_overflow"] > 0 else "Masih tertampung di dalam area parkir."
    )
    st.markdown(
        f'<div class="chart-note"><b>Penjelasan Grafik:</b> Puncak antrean terjadi di jam ke-<b>{hours[top]:g}</b> '
        f'(<b>{base["queue"][top]:.1f} truk</b>). {overflow_txt} Resource terpadat adalah <b>{worst}</b> '
        f'(indeks beban <b>{load[worst]:.0%}</b>).</div>',
        unsafe_allow_html=True
    )

    u_cols = st.columns(4)
    for col, (name, val) in zip(u_cols, load.items()):
        with col:
            st.progress(min(float(val), 1.0), text=f"{name}: {val:.0%}")

# ---------- TAB 3 ----------
with tabs[2]:
    st.subheader("Rekomendasi Skenario Perbaikan oleh AI")
    st.caption("Ditampilkan berurutan ke bawah agar mudah dibaca dan dibandingkan.")

    if st.button("✨ Buat 3 Skenario Rekomendasi", type="primary"):
        try:
            with st.spinner("AI sedang menyusun skenario..."):
                st.session_state["scenarios"] = ai_scenarios(p, base)
        except Exception as e:
            st.error(f"Skenario gagal dibuat: {e}")

    for idx, sc in enumerate(st.session_state.get("scenarios", []), start=1):
        st.markdown(f"""
        <div class="scenario-card">
            <div class="scenario-title">Skenario {idx}: {sc['name']}</div>
            <div class="scenario-desc">{sc['rationale']}</div>
            <div class="badge-row">
                <span class="badge b-bay">Loading Bay: {sc['num_bays']} unit</span>
                <span class="badge b-team">Tim Bongkar: {sc['num_teams']} tim</span>
                <span class="badge b-fork">Forklift: {sc['num_forklifts']} unit</span>
                <span class="badge b-work">Karyawan: {sc.get('num_workers', p['num_workers'])} orang</span>
            </div>
        </div>
        """, unsafe_allow_html=True)

# ---------- TAB 4 ----------
with tabs[3]:
    st.subheader("Perbandingan Biaya, Kapasitas & Keputusan")
    if "scenarios" not in st.session_state:
        st.info("Buat skenario terlebih dahulu di tab **3. Skenario AI**.")
    else:
        rows = []
        for sc in [{"name": "Kondisi saat ini", **p}] + st.session_state["scenarios"]:
            q = {**p, **{k: int(sc.get(k, p[k])) for k in RESOURCE_KEYS}}
            res = simulate(q)
            invest = sum((q[k] - p[k]) * costs[k] for k in RESOURCE_KEYS)
            rows.append({
                "Skenario": sc["name"],
                "Bay": q["num_bays"],
                "Tim": q["num_teams"],
                "Forklift": q["num_forklifts"],
                "Karyawan": q["num_workers"],
                "Tunggu (mnt)": round(res["avg_wait"], 1),
                "Luber (truk)": round(res["max_overflow"], 1),
                "Demurrage": round(res["demurrage"]),
                "Biaya tambahan": invest,
                "Total": round(res["demurrage"] + invest),
            })
        df = pd.DataFrame(rows)

        bar_fig = px.bar(
            df, x="Skenario", y=["Demurrage", "Biaya tambahan"],
            labels={"value": "Rupiah / hari", "variable": "Komponen"},
            title="Total Biaya Harian per Skenario",
            color_discrete_sequence=["#EF4444", "#2563EB"]
        )
        style_plotly(bar_fig, height=380, barmode="stack")
        st.plotly_chart(bar_fig, use_container_width=True)
        st.markdown(f'<div class="chart-note">{build_bar_explanation(rows)}</div>', unsafe_allow_html=True)

        donut_cols = st.columns(len(df))
        for col, row in zip(donut_cols, rows):
            donut = px.pie(
                names=["Demurrage", "Biaya tambahan"],
                values=[row["Demurrage"], row["Biaya tambahan"]],
                hole=0.6,
                color_discrete_sequence=["#EF4444", "#2563EB"],
            )
            donut.update_traces(sort=False, textinfo="percent", textposition="inside")
            style_plotly(donut, height=250)
            donut.update_layout(
                title=dict(text=row["Skenario"], font=dict(size=12)),
                showlegend=False,
                margin=dict(t=46, b=10, l=10, r=10),
            )
            col.plotly_chart(donut, use_container_width=True)
        st.markdown(f'<div class="chart-note">{build_donut_explanation(rows)}</div>', unsafe_allow_html=True)

        render_scenario_table(df)
        st.download_button(
            "⬇️ Unduh Laporan (CSV)",
            df.to_csv(index=False, sep=";").encode("utf-8-sig"),
            "laporan_dockwise.csv", "text/csv"
        )

        cand = df[df["Skenario"] != "Kondisi saat ini"].copy()
        pool = cand if not cand.empty else df

        hemat = pool.loc[pool["Total"].idxmin()]
        max_wait = max(pool["Tunggu (mnt)"].max() - pool["Tunggu (mnt)"].min(), 1e-6)
        max_cost = max(pool["Total"].max() - pool["Total"].min(), 1e-6)
        pool = pool.assign(
            _score=(pool["Tunggu (mnt)"] - pool["Tunggu (mnt)"].min()) / max_wait
            + (pool["Total"] - pool["Total"].min()) / max_cost
        )
        optimal = pool.loc[pool["_score"].idxmin()]
        agresif = pool.sort_values(["Tunggu (mnt)", "Luber (truk)", "Total"]).iloc[0]

        st.markdown("### Ringkasan Klasifikasi Skenario")
        r1, r2, r3 = st.columns(3)
        cards = [
            (r1, "💸 PALING HEMAT", "#ECFDF5", "#047857", hemat, "Total biaya harian paling rendah dibanding opsi lain."),
            (r2, "⚖️ PALING OPTIMAL", "#EFF6FF", "#1D4ED8", optimal, "Keseimbangan terbaik antara penurunan antrean dan tambahan investasi."),
            (r3, "🚀 KAPASITAS TERKUAT", "#FFFBEB", "#B45309", agresif, "Penurunan waktu tunggu & risiko luberan parkir paling agresif."),
        ]
        for col, tag, bg, fg, row, note in cards:
            with col:
                st.markdown(f"""
                <div class="rank-card">
                    <span class="rank-tag" style="background:{bg};color:{fg};">{tag}</span>
                    <div class="rank-name">{row['Skenario']}</div>
                    <div class="rank-meta">
                        Total: <b>{fmt_rp(row['Total'])}/hari</b><br>
                        Tunggu: <b>{row['Tunggu (mnt)']} mnt</b> • Luber: <b>{row['Luber (truk)']} truk</b><br>
                        Karyawan: <b>{row['Karyawan']} orang</b> • {note}
                    </div>
                </div>
                """, unsafe_allow_html=True)
