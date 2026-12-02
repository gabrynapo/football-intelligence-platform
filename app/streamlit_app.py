"""Brighton season dashboard. Launch: streamlit run app/streamlit_app.py."""

from datetime import datetime, timezone
from base64 import b64encode
from html import escape
from pathlib import Path
import os
import sys
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "app"))
from football_intelligence.analytics import season_label, season_options
from football_intelligence.understat_data import UnderstatSource
from football_intelligence.dashboard_client import ApiDashboardSource
from match_view import render_match_page
from understat_view import render_dashboard

ROME = ZoneInfo("Europe/Rome")
st.set_page_config(page_title="Brighton | Football Intelligence", page_icon="⚽", layout="wide")
st.markdown("""<style>
.block-container {max-width:1480px; padding-top:2rem; padding-bottom:3rem;}
h1,h2,h3 {letter-spacing:-.035em;}
[data-testid="stSidebar"] {border-right:1px solid #e4eaf3;}
[data-testid="stMetric"] {background:white; border:1px solid #e6ecf5; border-radius:14px; padding:18px 20px;}
[data-testid="stMetricValue"] {font-weight:750; color:#123456;}
.brand {font-weight:800;font-size:22px;line-height:1.2;margin:8px 0 30px;}
.brand small {display:block;font-size:10px;letter-spacing:2px;color:#7c8ba1;margin-top:10px;}
.crest {display:inline-block;width:56px;height:56px;object-fit:contain;vertical-align:middle;margin-right:10px;}
.hero {background:linear-gradient(115deg,#102c51,#135b9b);border-radius:20px;padding:32px 38px;color:white;margin:5px 0 24px;position:relative;overflow:hidden;}
.hero:after {content:'';position:absolute;right:-40px;top:-120px;width:430px;height:430px;border:1px solid #ffffff22;border-radius:50%;box-shadow:0 0 0 55px #ffffff05,0 0 0 110px #ffffff04;pointer-events:none;}
.hero h1 {color:white;font-size:40px;margin:10px 0 4px;font-weight:800;}
.hero p {color:#c6d9ed;margin:0;font-size:16px;}
.eyebrow {font-size:11px;letter-spacing:2px;font-weight:700;color:#9dc8f6;}
.pill {display:inline-block;background:#ffffff18;border:1px solid #ffffff26;border-radius:30px;padding:5px 12px;margin-top:18px;font-size:12px;}
.stat-card {background:white;border:1px solid #e6ecf5;border-radius:14px;padding:18px 20px;height:134px;box-sizing:border-box;overflow:hidden;}
.stat-card .label {font-size:14px;color:#6c7e97;font-weight:600;margin-bottom:10px;}
.stat-card .value {font-size:34px;font-weight:750;color:#123456;line-height:40px;height:40px;letter-spacing:-.02em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.stat-card .sub {font-size:12px;color:#6c7e97;margin-top:10px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.form-sequence {display:flex;gap:8px;align-items:center;height:40px;}
.form-badge {display:inline-flex;align-items:center;justify-content:center;width:34px;height:34px;border-radius:9px;font-size:14px;font-weight:800;}
.form-badge-W {background:#dff4ec;color:#197355}.form-badge-D {background:#fff1d6;color:#986c1d}.form-badge-L {background:#fde6e4;color:#b14641}
.back-link {display:inline-block;margin-top:18px;font-size:14px;font-weight:600;color:#135b9b;text-decoration:none;}
.scoreboard {background:linear-gradient(115deg,#102c51,#135b9b);border-radius:20px;padding:26px 32px;color:white;margin:14px 0 8px;text-align:center;}
.scoreboard .season {font-size:11px;letter-spacing:2px;font-weight:700;color:#9dc8f6;text-transform:uppercase;}
.scoreboard .teams {display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:24px;margin:14px 0 6px;}
.scoreboard .team {font-size:24px;font-weight:750;display:flex;align-items:center;gap:14px;}
.scoreboard .team.home {justify-content:flex-end;text-align:right;}
.scoreboard .team.away {justify-content:flex-start;text-align:left;}
.crest-badge {width:48px;height:48px;object-fit:contain;flex:none;filter:drop-shadow(0 1px 2px #0006);}
.scoreboard .score {font-size:48px;font-weight:800;letter-spacing:-.02em;white-space:nowrap;}
.scoreboard .halftime {font-size:14px;color:#c6d9ed;}
.scoreboard .meta {font-size:13px;color:#c6d9ed;margin-top:10px;}
.timeline {background:white;border:1px solid #e6ecf5;border-radius:14px;padding:6px 16px;}
.tl-row {display:grid;grid-template-columns:1fr 64px 1fr;align-items:center;border-bottom:1px solid #eef2f8;padding:8px 0;}
.tl-row:last-child {border-bottom:none;}
.tl-side {display:flex;gap:10px;align-items:center;font-size:14px;color:#15253F;}
.tl-side.home {justify-content:flex-start;text-align:right;flex-direction:row-reverse;}
.tl-side span {color:#6c7e97;font-size:12px;}
.tl-side .kind {font-size:11px;color:#6c7e97;text-transform:uppercase;letter-spacing:1px;}
.tl-side .icon {font-size:18px;}
.tl-minute {text-align:center;font-weight:750;color:#123456;font-size:13px;}
.stat-list {background:white;border:1px solid #e6ecf5;border-radius:14px;padding:12px 18px;}
.stat-row {padding:8px 0;}
.stat-values {display:flex;justify-content:space-between;font-size:14px;color:#15253F;margin-bottom:6px;}
.stat-values span {color:#6c7e97;}
.stat-bar {display:flex;gap:2px;height:8px;}
.stat-bar div {border-radius:4px;}
.pitch-wrap {max-width:540px;margin:8px auto 0;}
.pitch-team {font-size:13px;font-weight:700;color:#123456;text-align:center;padding:6px 0;}
.pitch {position:relative;aspect-ratio:68/105;border-radius:12px;overflow:hidden;
  background:repeating-linear-gradient(180deg,#2f8f4e 0 9.09%,#2a8547 9.09% 18.18%);}
.pitch .halfway {position:absolute;left:0;right:0;top:50%;border-top:2px solid #ffffff80;}
.pitch .circle {position:absolute;left:50%;top:50%;width:26%;aspect-ratio:1;border:2px solid #ffffff80;border-radius:50%;transform:translate(-50%,-50%);}
.pitch .box {position:absolute;left:21%;width:58%;height:15.7%;border:2px solid #ffffff80;box-sizing:border-box;}
.pitch .six {position:absolute;left:37%;width:26%;height:5.2%;border:2px solid #ffffff80;box-sizing:border-box;}
.pitch .top {top:0;border-top:none;} .pitch .bottom {bottom:0;border-bottom:none;}
.pl {position:absolute;transform:translate(-50%,-50%);display:flex;flex-direction:column;align-items:center;width:86px;text-align:center;}
.shirt {display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;border-radius:50%;font-size:12px;font-weight:800;border:2px solid white;box-shadow:0 1px 3px #0005;flex:none;}
.pname {font-size:11px;font-weight:700;color:white;text-shadow:0 1px 2px #000b;margin-top:2px;max-width:86px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.pmarks {font-size:10px;color:white;min-height:12px;text-shadow:0 1px 2px #000b;}
.bench {background:white;border:1px solid #e6ecf5;border-radius:14px;padding:12px 16px;margin:8px 0 12px;}
.bench-title {font-weight:700;color:#123456;font-size:14px;margin-bottom:6px;}
.bench-row {display:flex;gap:10px;align-items:center;padding:6px 0;border-bottom:1px solid #eef2f8;font-size:13px;color:#15253F;}
.bench-row:last-child {border-bottom:none;}
.bench-row span {color:#6c7e97;font-size:12px;}
.bench .pmarks {text-shadow:none;}
.bench .shirt {width:26px;height:26px;font-size:11px;box-shadow:none;}
div[data-testid="stTabs"] {margin-top:24px;}
button[data-baseweb="tab"] {font-size:15px;}
@media(max-width:700px){.hero{padding:24px}.hero h1{font-size:29px}.block-container{padding-top:1rem}}
</style>""", unsafe_allow_html=True)


with st.sidebar:
    logo_data = b64encode((ROOT / "resources" / "logo_brighton.png").read_bytes()).decode("ascii")
    st.markdown(f'<div class="brand"><img class="crest" src="data:image/png;base64,{logo_data}" alt="Brighton & Hove Albion logo"> Brighton<small>FOOTBALL INTELLIGENCE</small></div>', unsafe_allow_html=True)
    st.caption("YOUR VIEW OF THE CLUB")

backend_url = os.environ.get("FOOTBALL_API_BASE_URL", "").strip()
try:
    source = ApiDashboardSource(backend_url) if backend_url else UnderstatSource()
except ValueError:
    st.error("FOOTBALL_API_BASE_URL must be a valid HTTP(S) backend URL.")
    st.stop()
match_id = st.query_params.get("match")
if match_id:
    # Opened from a fixture's Details link in a new browser tab: show only that match.
    render_match_page(source, match_id)
    st.stop()
catalog = source.catalog()
if not catalog.data:
    st.error(catalog.error or "The season catalogue is unavailable.")
    st.stop()
try:
    seasons = season_options(catalog.data)
except (KeyError, TypeError, ValueError):
    st.error("The season catalogue is invalid.")
    st.stop()

with st.sidebar:
    season = st.selectbox("Season", seasons, format_func=season_label)
    st.caption("Historical seasons: local Understat CSVs. Current season: xGTables (Sportmonks).")
    refresh = st.button("Refresh season", width="stretch")
    st.divider()
    st.markdown("**One club, every perspective.**")
    st.caption("Results, expected goals and the players behind the numbers.")
    st.divider()
    st.caption("Data: Sportmonks via xGTables (current season) · Understat (past seasons) · ESPN (fixtures and match pages)."
               "\n\nNo API token required.")

st.markdown(f'<div class="hero"><div class="eyebrow">PREMIER LEAGUE / SEASON CENTRE</div><h1>Brighton, beyond the score.</h1><p>Results, expected goals and numbers behind the Albion season.</p><span class="pill">SEASON {season_label(season)}</span> <span class="pill">BRIGHTON & HOVE ALBION</span></div>', unsafe_allow_html=True)
with st.spinner("Loading season data…"):
    dataset = source.season(season, refresh=refresh)
render_dashboard(source, season, dataset)
st.divider()
st.caption("Football Intelligence Platform · Data provided by Sportmonks via xGTables (xgtables.io) · Understat · ESPN · "
           "Descriptive analysis; no predictions generated.")
