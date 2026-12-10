"""Launcher for every Streamlit app in this project.

    streamlit run streamlit_app.py

The home page lists each app with a short description; the sidebar switches
between them. Each app still runs on its own too (see its README).
"""
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
# Apps import modules from their own folder (e.g. `from config import CONFIG`).
for folder in ["strategies/minervini", "strategies/weekly_cmo_momentum", "."]:
    path = str(ROOT / folder)
    if path not in sys.path:
        sys.path.insert(0, path)

# ---------------------------------------------------------------------------
# Apps: (file, page title, icon, url path, description, needs)
# ---------------------------------------------------------------------------
APPS = {
    "Minervini breakout": [
        ("strategies/minervini/dashboard.py", "Momentum Screener", "🔎", "screener",
         "Runs the Minervini breakout rules on today's data for India or US: momentum, "
         "small/mid-cap, VCP and 200-EMA scans, a single-stock check, and push results to mail.",
         "Internet · email secrets for Push to mail"),
        ("strategies/minervini/dashboard_live.py", "Live Portfolio", "🚀", "live-portfolio",
         "Open positions from Google Sheets checked against the exit rules: exit alerts, P&L by "
         "group, and a risk overview. Add ?user=gundu to the page URL for that sheet.",
         "Google Sheets credentials"),
        ("strategies/minervini/create_new_position.py", "Add Trade", "📝", "add-trade",
         "Form to record a new trade (symbol, price, shares, stop, recommended by) into the "
         "positions Google Sheet.",
         "Google Sheets credentials"),
        ("strategies/minervini/ravi_dashboard_live.py", "Live Portfolio (CSV)", "📁", "live-portfolio-csv",
         "The live portfolio view reading positions from the CSV files in "
         "strategies/minervini/positions/ instead of Google Sheets.",
         "Internet only"),
    ],
    "Momentum scanners": [
        ("strategies/weekly_cmo_momentum/app.py", "Weekly Breakout Scanner", "📈", "weekly-breakouts",
         "Fresh 52-week closing-high breakouts on the weekly chart with weekly and monthly CMO. "
         "Pick any universe file, then download or email the results.",
         "Internet · email secrets for Push to mail"),
        ("strategies/ema220_momentum/dashboard.py", "EMA-220 Momentum Score", "⚡", "ema220-momentum",
         "Scores Nifty 500 or S&P 500 stocks from 0 to 100 on trend, breakout, volume, CCI and ATR, "
         "and lists the high- and medium-quality setups.",
         "Internet only"),
    ],
}

pages = {
    section: [st.Page(str(ROOT / f), title=t, icon=i, url_path=u) for f, t, i, u, _, _ in apps]
    for section, apps in APPS.items()
}


def home():
    st.title("📊 Swing Trading Apps")
    st.caption("All the Streamlit apps in this project. Pick one below or from the sidebar.")

    for section, apps in APPS.items():
        st.subheader(section)
        cols = st.columns(2)
        for n, ((_, title, icon, _, desc, needs), page) in enumerate(zip(apps, pages[section])):
            with cols[n % 2].container(border=True, height="stretch"):
                st.markdown(f"#### {icon} {title}")
                st.write(desc)
                st.caption(f"Needs: {needs}")
                st.page_link(page, label=f"Open {title}", icon="➡️")

    st.divider()
    st.caption("Strategy rules and setup for each app are in the README of its folder under strategies/.")


nav = st.navigation(
    {"": [st.Page(home, title="Home", icon="🏠", default=True)], **pages},
)
nav.run()
