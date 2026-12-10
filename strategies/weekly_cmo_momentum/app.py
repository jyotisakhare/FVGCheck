"""Streamlit app for the weekly 52-week-closing-high breakout scan.

    streamlit run strategies/weekly_cmo_momentum/app.py

Pick a universe file, run the scan, review the matches, then download them or
push them to mail (same Gmail settings as the Minervini screener).
"""
import datetime
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root, for `common`
from common.paths import UNIVERSES_DIR
from common.send_email import dict_to_html_table_columns, send_mail
from common.universe import load_symbols
from weekly_breakout_scanner import results_to_frame, scan_weekly_momentum

WORKERS = 8  # parallel Yahoo Finance downloads

st.set_page_config(page_title="Weekly Breakout Scanner", page_icon=":chart_with_upwards_trend:", layout="wide")


# ================= HELPERS =================
def universe_files():
    return sorted(p.stem for p in UNIVERSES_DIR.glob("*.csv"))


def is_india(symbols):
    return any(s.upper().endswith((".NS", ".BO")) for s in symbols)


def scan(symbols, progress, status):
    """Scan symbols in parallel; update the progress bar as each one finishes."""
    results, done = [], 0
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(scan_weekly_momentum, s): s for s in symbols}
        for future in as_completed(futures):
            done += 1
            row = future.result()
            if isinstance(row, dict) and row:
                results.append(row)
            progress.progress(done / len(symbols))
            status.caption(f"Scanned {done} of {len(symbols)} · {len(results)} matches · last: {futures[future]}")
    return results


def display_frame(df, india):
    """Rename/convert columns for display and add a chart link."""
    out = df.copy()
    if not india:  # scanner reports market cap in crore of the stock's own currency
        out["Market Cap (INR Cr)"] = out["Market Cap (INR Cr)"] / 100  # crore -> billion
        out = out.rename(columns={"Market Cap (INR Cr)": "Market Cap ($B)"})
    out.insert(1, "Chart", "https://finance.yahoo.com/quote/" + out["Symbol"])
    return out


def column_config(india):
    cap_col = "Market Cap (INR Cr)" if india else "Market Cap ($B)"
    return {
        "Symbol": st.column_config.TextColumn("Symbol", pinned=True),
        "Chart": st.column_config.LinkColumn("Chart", display_text="Open ↗"),
        "Close": st.column_config.NumberColumn("Close", format="%.2f"),
        "Weekly Change_%": st.column_config.NumberColumn("Week %", format="%+.2f%%"),
        "52W High": st.column_config.NumberColumn("52W High", format="%.2f"),
        "DistanceFromHigh_%": st.column_config.NumberColumn("From 52W High", format="%.2f%%"),
        "Avg Weekly Vol": st.column_config.NumberColumn("Avg Weekly Vol", format="compact"),
        "Prior 52W Closing High": st.column_config.NumberColumn("Prior 52W Close High", format="%.2f"),
        cap_col: st.column_config.NumberColumn(cap_col, format="%.0f" if india else "%.1f"),
        "Weekly CMO": st.column_config.ProgressColumn("Weekly CMO", min_value=-100, max_value=100, format="%d"),
        "Monthly CMO": st.column_config.ProgressColumn("Monthly CMO", min_value=-100, max_value=100, format="%d"),
    }


# ================= PAGE =================
st.title("📈 Weekly Breakout Scanner")
st.caption("Fresh 52-week closing-high breakouts on the weekly chart, with weekly and monthly CMO.")

with st.expander("Scan rules"):
    st.markdown(
        "- This week's close is above the **prior 52-week highest weekly close**\n"
        "- Each of the previous **5 weeks closed below** its own prior 52-week closing high (a new breakout)\n"
        "- Close is within **10% of the 52-week high**\n"
        "- 20-week average weekly volume **> 500,000**\n\n"
        "Results are sorted by weekly % change. CMO bars run from -100 to +100."
    )

files = universe_files()
col_pick, col_btn = st.columns([3, 1], vertical_alignment="bottom")
with col_pick:
    universe = st.selectbox(
        "Universe file (from universes/)",
        files,
        index=files.index("nifty500") if "nifty500" in files else 0,
    )
symbols = load_symbols(universe)
with col_btn:
    run = st.button("Run scan", type="primary", width="stretch", disabled=not symbols)
st.caption(f"{len(symbols)} symbols in `{universe}.csv`")

if run:
    progress = st.progress(0.0)
    status = st.empty()
    results = scan(symbols, progress, status)
    progress.empty()
    status.empty()
    st.session_state.weekly_scan = {
        "universe": universe,
        "scanned": len(symbols),
        "time": datetime.datetime.now(),
        "df": results_to_frame(results),
    }

# ================= RESULTS =================
last = st.session_state.get("weekly_scan")
if last is None:
    st.info("Pick a universe and press **Run scan**. A full Nifty 500 scan takes a few minutes.")
    st.stop()

df = last["df"]
india = is_india(load_symbols(last["universe"]))
st.divider()
st.subheader(f"Results · {last['universe']}")
st.caption(f"Scanned {last['time']:%d %b %Y %H:%M}")

m1, m2, m3, m4 = st.columns(4)
m1.metric("Stocks scanned", last["scanned"])
m2.metric("Breakouts", len(df))
if not df.empty:
    m3.metric("Avg weekly change", f"{df['Weekly Change_%'].mean():+.2f}%")
    top = df.iloc[0]
    m4.metric("Strongest", top["Symbol"], f"{top['Weekly Change_%']:+.2f}%")

if df.empty:
    st.warning("No stocks matched the breakout rules this week.")
    st.stop()

st.dataframe(
    display_frame(df, india),
    column_config=column_config(india),
    hide_index=True,
    width="stretch",
    height=min(36 * (len(df) + 1) + 4, 640),
)

# ================= ACTIONS =================
c1, c2, _ = st.columns([1, 1, 3])
with c1:
    st.download_button(
        "⬇️ Download CSV",
        df.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"weekly_breakouts_{last['universe']}_{last['time']:%Y%m%d_%H%M}.csv",
        mime="text/csv",
        width="stretch",
    )
with c2:
    push = st.button("✉️ Push to mail", width="stretch")

if push:
    subject = f"Weekly breakouts · {last['universe']} · {last['time']:%d %b %Y}"
    html_body = (
        f"<h2>Weekly breakouts — {last['universe']}</h2>"
        f"<p>{len(df)} of {last['scanned']} stocks · scanned {last['time']:%d %b %Y %H:%M}</p><hr/>"
        + dict_to_html_table_columns(df.to_dict("records"))
    )
    try:
        send_mail(subject, html_body)
        st.success("Email sent successfully!")
    except Exception as e:
        st.error(f"Email not sent: {e}")
