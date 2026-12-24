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

.panel, .glossary-card, .scenario-card, .rank-card, .chart-note, [data-testid="stMetric"] {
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
.stApp[data-dockwise-theme="dark"] .scenario
