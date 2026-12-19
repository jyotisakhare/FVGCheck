import altair as alt
import streamlit as st
import pandas as pd
import time
import sys

from config import CONFIG
from symbol_loader import latest_cmo
from sheetutils import connect_google_sheets, read_sheet
from symbol_loader import fetch_symbol
from portfolio import Portfolio

# =========================================================
# CONFIG
# =========================================================
REFRESH = 300

# GOOGLE SHEET NAMES
INDIA_SHEET = "positions"
US_SHEET = "positions_us"

# =========================================================
# STREAMLIT PAGE (must be the first Streamlit call)
# =========================================================
st.set_page_config(
    page_title="Live Positions",
    page_icon=":rocket:",
    layout="wide",
)

# =========================================================
# GOOGLE SHEETS CONNECTION
# =========================================================
gs_client = connect_google_sheets()

# =========================================================
# HEADER + MARKET
# =========================================================
head_l, head_r = st.columns([3, 2], vertical_alignment="bottom")
with head_l:
    st.title("🚀 Live Pro Dashboard")
with head_r:
    market = st.segmented_control(
        "Market",
        ["INDIA", "US"],
        default="INDIA",
        key="market_select1",
        label_visibility="collapsed",
    ) or "INDIA"

CONFIG["MARKET"] = market
CURRENCY = "₹" if market == "INDIA" else "$"

# =========================================================
# SELECT SHEET
# =========================================================
user = st.query_params.get("user", "jyoti")
if market == "INDIA":
    if user == "gundu":
        SHEET_NAME = INDIA_SHEET + "_gundu"
    elif user == "grow":
        SHEET_NAME = INDIA_SHEET + "_grow_j"
    elif user == "sagar":
        SHEET_NAME = INDIA_SHEET + "_sagar"
    else:
        SHEET_NAME = INDIA_SHEET
else:
    if user == "jyoti":
        SHEET_NAME = US_SHEET
    else :
        SHEET_NAME = ""

# =========================================================
# DISPLAY HELPERS
# =========================================================
def money(value):
    return f"{CURRENCY}{value:,.0f}"


def signed_money(value):
    return f"{'+' if value >= 0 else '-'}{CURRENCY}{abs(value):,.0f}"


def pct_change(current, invested):
    return ((current - invested) / invested) * 100 if invested else 0.0


def kpi_row(invested, current):
    """Invested / current value / P&L cards for one group of positions."""
    c1, c2, c3 = st.columns(3)
    c1.metric("Invested", money(invested), border=True)
    c2.metric("Current value", money(current), delta=signed_money(current - invested), border=True)
    pnl_pct = pct_change(current, invested)
    c3.metric("P&L", f"{pnl_pct:+.2f}%", delta=signed_money(current - invested), border=True)


def _color_signed(value):
    if pd.isna(value) or value == 0:
        return ""
    return "color: #16a34a; font-weight: 600" if value > 0 else "color: #dc2626; font-weight: 600"


def _color_cmo(value):
    if pd.isna(value):
        return ""
    if value >= 25:
        return "color: #16a34a; font-weight: 600"
    if value <= -25:
        return "color: #dc2626; font-weight: 600"
    return "color: #6b7280"


def _row_highlight(row):
    if row.get("Action") == "🔴 EXIT":
        return ["background-color: rgba(220, 38, 38, 0.08)"] * len(row)
    return [""] * len(row)


def positions_table(frame, key):
    """Styled, colour-coded positions table."""
    if frame.empty:
        st.info("No positions in this group.")
        return

    view = frame.copy()
    view["Action"] = view["Action"].map({"EXIT": "🔴 EXIT", "HOLD": "🟢 HOLD"}).fillna(view["Action"])
    view["Partial"] = view["Partial"].map({True: "✅", False: ""})
    view["Chart"] = "https://www.tradingview.com/chart/?symbol=" + view["Symbol"].map(
        lambda s: "NSE:" + s[:-3] if s.endswith(".NS") else s
    )

    first = ["Symbol", "Action", "Reason", "Price", "Day%", "PnL %", "Highest", "CMO", "Days",
             "Invested", "Shares", "Partial"]
    order = ([c for c in first if c in view.columns]
             + [c for c in view.columns if c not in first and c != "Chart"] + ["Chart"])
    view = view[order]

    styled = (
        view.style
        .apply(_row_highlight, axis=1)
        .map(_color_signed, subset=["Day%", "PnL %", "Highest"])
        .map(_color_cmo, subset=["CMO"])
        .format({"Day%": "{:+.2f}%", "PnL %": "{:+.2f}%", "Highest": "{:.2f}%",
                 "Price": "{:,.2f}", "Invested": CURRENCY + "{:,.0f}", "Shares": "{:,.0f}", "CMO": "{:+.0f}"})
    )

    st.dataframe(
        styled,
        key=key,
        hide_index=True,
        width="stretch",
        height=min(36 * (len(view) + 1) + 4, 720),
        column_config={
            "Symbol": st.column_config.TextColumn("Symbol", pinned=True),
            "Reason": st.column_config.TextColumn("Signal"),
            "Highest": st.column_config.TextColumn("From high", help="Distance below the highest price since entry"),
            "CMO": st.column_config.TextColumn("Weekly CMO", help="Chande Momentum Oscillator on weekly closes (-100..100); green ≥ 25, red ≤ -25"),
            "Partial": st.column_config.TextColumn("Partial", width="small"),
            "Chart": st.column_config.LinkColumn("Chart", display_text="Open ↗"),
        },
    )


def cal_day_change():
    if len(df) >= 2:
        prev_close = df.iloc[-2]["Close"]
        day_change = (
                             (row["Close"] - prev_close)
                             / prev_close
                     ) * 100
    else:
        day_change = 0
    return day_change


try:

    # =====================================================
    # READ GOOGLE SHEET
    # =====================================================
    positions_df = read_sheet(SHEET_NAME, gs_client)

    positions_df["Entry Date"] = pd.to_datetime(
        positions_df["Entry Date"],
        dayfirst=True
    )

    portfolio = Portfolio(
        CONFIG["INITIAL_CAPITAL"],
        CONFIG
    )

    # =====================================================
    # LOAD POSITIONS
    # =====================================================
    for _, r in positions_df.iterrows():

        portfolio.positions[r["Symbol"]] = {
            "entry": float(r["Entry Price"]),
            "shares": float(r["Shares"]),
            "highest": float(r["Highest"]),
            "partial": r["Partial"] == "TRUE",
            "stop": float(r["Stop"]),
            "entry_date": r["Entry Date"],
            "recommended_by": r["Recom By"],
        }

    results = []

    results_trade_team = []

    # =====================================================
    # ANALYZE POSITIONS
    # =====================================================
    for symbol, pos in portfolio.positions.items():

        print(f"checking live {symbol}")

        df = fetch_symbol(symbol)

        if df is None:
            continue

        row = df.iloc[-1]

        day_change = cal_day_change()

        i = len(df) - 1

        try:
            entry_idx = df.index.get_loc(
                pos["entry_date"]
            )
            days = i - entry_idx
            # Highest price since entry
            highest_since_entry = (
                df.iloc[entry_idx:i + 1]["High"].max()
            )
        except Exception as e:
            exc_type, exc_obj, exc_tb = sys.exc_info()
            file_name = exc_tb.tb_frame.f_code.co_filename
            print(f"Exception [{exc_type.__name__}] in {file_name} at line {exc_tb.tb_lineno}: {e}")
            days = 0
            highest_since_entry = row["High"]

        # =================================================
        # EXIT LOGIC
        # =================================================
        exit_reason = None

        if row["Close"] < pos["stop"]:
            exit_reason = "HARD STOP"

        try:
            entry_idx = df.index.get_loc(
                pos["entry_date"]
            )
            days = i - entry_idx
        except:
            days = 0

        # =================================================
        # FAILED BREAKOUT
        # =================================================
        if (
            not exit_reason
            and CONFIG["MARKET"] == "INDIA"
        ):

            if (
                3 <= days <= 5
                and row["Close"] < 0.97 * pos["entry"]
            ):

                exit_reason = "FAILED BREAKOUT"

        pos["highest"] = highest_since_entry

        # =================================================
        # CORE EXIT LOGIC
        # =================================================
        exit_flag, exit_reason = portfolio.check_exit(
            symbol,
            row,
            i,
            CONFIG,
            df
        )

        if (not pos["partial"]
                and row["Close"] >= CONFIG["PARTIAL_PROFIT"] * pos["entry"]
                and pos["shares"] > 1
                and pos["recommended_by"] != "Trade team" and pos["recommended_by"] != "twitter"
        ):
            exit_flag = True
            exit_reason = "PARTIAL_PROFIT"

        action = "EXIT" if exit_flag else "HOLD"

        # =================================================
        # NEXT STOP
        # =================================================
        if pos["partial"]:

            next_stop = (
                CONFIG["TRAIL_AFTER_PARTIAL"]
                * highest_since_entry
            )

        else:

            next_stop = (
                CONFIG["TRAIL_INITIAL"]
                * highest_since_entry
            )

        pnl = (
            (row["Close"] - pos["entry"])
            / pos["entry"]
        ) * 100
        distance_from_high = ((row["Close"] - highest_since_entry)/ highest_since_entry) * 100
        data = {
            "Symbol": symbol,
            "Reason": exit_reason if exit_reason else "",
            "Day%": round(day_change, 2),
            "PnL %": round(pnl, 2),
            "Highest": round(distance_from_high, 2),
            # "Next Stop": round(next_stop, 2),
            "Days": days,
            "Invested": round(pos["entry"]*pos["shares"]),
            "Shares": pos["shares"],
            "Price": round(row["Close"], 2),
            "Partial": pos["partial"],
            "Action": action,
            "CMO": row["Weekly_CMO"],
        }

        # =================================================
        # SPLIT TRADE TEAM
        # =================================================
        if pos["recommended_by"] == "Trade team" or pos["recommended_by"] == "twitter":

            results_trade_team.append(data)

        else:

            data["By"] = pos["recommended_by"]

            results.append(data)

    total_invested = 0
    total_invested_trade = 0
    current_val = 0
    current_val_trade_team = 0
    for result in results:
        total_invested = total_invested + result["Invested"]
        current_val = round(current_val + (result["Price"] * result["Shares"]), 2)
    for result in results_trade_team:
        total_invested_trade = total_invested_trade + result["Invested"]
        current_val_trade_team = round(current_val_trade_team + (result["Price"] * result["Shares"]), 2)

    final_invested = total_invested + total_invested_trade
    final_current_val = current_val + current_val_trade_team

    # =====================================================
    # SORT RESULTS
    # =====================================================
    results.sort(
        key=lambda x: x["Invested"],
        reverse=True
    )

    results_trade_team.sort(
        key=lambda x: x["Invested"],
        reverse=True
    )

    # =====================================================
    # DATAFRAMES
    # =====================================================
    df_live = pd.DataFrame(results)

    df_live_trade_team = pd.DataFrame(
        results_trade_team
    )

    # =====================================================
    # DISPLAY
    # =====================================================
    exit_frames = [f[f["Action"] == "EXIT"] for f in (df_live, df_live_trade_team) if not f.empty]
    all_exits = pd.concat(exit_frames, ignore_index=True) if exit_frames else pd.DataFrame()

    st.caption(
        f"Sheet **{SHEET_NAME}** · {len(df_live) + len(df_live_trade_team)} positions · "
        f"updated {pd.Timestamp.now():%d %b %Y, %H:%M}"
    )

    # ----- Exit alert first: it's what needs action -----
    if not all_exits.empty:
        by_reason = all_exits["Reason"].replace("", "exit").value_counts()
        summary = " · ".join(f"{n} {reason}" for reason, n in by_reason.items())
        st.error(f"🚨 **{len(all_exits)} exit signal{'s' if len(all_exits) != 1 else ''}**: {summary}")
        with st.expander("Show positions to exit"):
            st.dataframe(
                all_exits[["Symbol", "Reason", "Price", "PnL %", "Days", "Invested"]]
                .sort_values("PnL %")
                .style.map(_color_signed, subset=["PnL %"])
                .format({"PnL %": "{:+.2f}%", "Price": "{:,.2f}", "Invested": CURRENCY + "{:,.0f}"}),
                hide_index=True,
                width="stretch",
                column_config={"Reason": st.column_config.TextColumn("Signal")},
            )
    else:
        st.success("✅ No exit signals: all positions are on HOLD.")

    st.subheader("Overall")
    kpi_row(final_invested, final_current_val)

    tab_mine, tab_team = st.tabs([
        f"📁 My positions ({len(df_live)})",
        f"👥 Trade team ({len(df_live_trade_team)})",
    ])
    with tab_mine:
        kpi_row(total_invested, current_val)
        positions_table(df_live, "table_mine")
    with tab_team:
        kpi_row(total_invested_trade, current_val_trade_team)
        positions_table(df_live_trade_team, "table_team")

except Exception as e:
    exc_type, exc_obj, exc_tb = sys.exc_info()
    file_name = exc_tb.tb_frame.f_code.co_filename
    print(f"Exception [{exc_type.__name__}] in {file_name} at line {exc_tb.tb_lineno}: {e}")
    st.error(f"Could not load the portfolio: {e}")
    st.caption(f"{exc_type.__name__} in {file_name}, line {exc_tb.tb_lineno}")

# =========================================================
# RISK OVERVIEW
# =========================================================
st.divider()
st.subheader("🧠 Risk overview")

if 'df_live' in locals() and not (df_live.empty and df_live_trade_team.empty):

    everything = pd.concat([df_live, df_live_trade_team], ignore_index=True)
    total_positions = len(everything)
    exit_count = int((everything["Action"] == "EXIT").sum())
    winners = int((everything["PnL %"] > 0).sum())
    best = everything.loc[everything["PnL %"].idxmax()]
    worst = everything.loc[everything["PnL %"].idxmin()]
    biggest = everything.loc[everything["Invested"].idxmax()]
    invested_total = everything["Invested"].sum()

    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Total positions", total_positions, border=True)
    r2.metric("Exit signals", exit_count, border=True)
    r3.metric("Winners / losers", f"{winners} / {total_positions - winners}",
              help="Positions above / at-or-below their entry price", border=True)
    share = biggest["Invested"] / invested_total * 100 if invested_total else 0
    r4.metric(f"Largest position ({share:.1f}% of capital)", biggest["Symbol"], border=True)

    r5, r6, _, _ = st.columns(4)
    r5.metric("Best performer", best["Symbol"], f"{best['PnL %']:+.2f}%", border=True)
    r6.metric("Worst performer", worst["Symbol"], f"{worst['PnL %']:+.2f}%", border=True)

    st.markdown("**P&L % by position**")
    chart_df = everything[["Symbol", "PnL %"]].rename(columns={"PnL %": "PnL"})
    chart = (
        alt.Chart(chart_df)
        .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
        .encode(
            x=alt.X("Symbol:N", sort="-y", title=None, axis=alt.Axis(labelAngle=-60)),
            y=alt.Y("PnL:Q", title="P&L %"),
            color=alt.condition(alt.datum.PnL > 0, alt.value("#16a34a"), alt.value("#dc2626")),
            tooltip=["Symbol", alt.Tooltip("PnL:Q", title="P&L %", format="+.2f")],
        )
        .properties(height=300)
    )
    st.altair_chart(chart, width="stretch")

else:

    st.info("No active positions")

# =========================================================
# AUTO REFRESH
# =========================================================
st.caption(f"Prices refresh automatically every {REFRESH // 60} minutes.")

from common.streamlit_utils import auto_refresh  # repo root is on sys.path via symbol_loader

auto_refresh(REFRESH, "live_portfolio")