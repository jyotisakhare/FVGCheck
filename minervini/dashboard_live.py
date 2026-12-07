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
# GOOGLE SHEETS CONNECTION
# =========================================================

gs_client = connect_google_sheets()

# =========================================================
# STREAMLIT PAGE
# =========================================================
st.set_page_config(
    page_title="Live Positions",
    page_icon=":rocket:", # Can be an emoji, a path to an image, or a PIL Image object
    layout="wide",
)

st.title("🚀 Live Pro Dashboard")

# =========================================================
# MARKET
# =========================================================
market = st.selectbox(
    "Market",
    ["INDIA", "US"],
    key="market_select1"
)

CONFIG["MARKET"] = market

# =========================================================
# SELECT SHEET
# =========================================================
user = st.query_params.get("user", "jyoti")
if market == "INDIA":
    if st.query_params["user"] == "gundu":
        SHEET_NAME = INDIA_SHEET + "_gundu"
    else:
        SHEET_NAME = INDIA_SHEET
else:
    SHEET_NAME = US_SHEET

# =========================================================
# LIVE PORTFOLIO
# =========================================================
st.header(f"📁 Live Portfolio {market}")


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
    col01, col02, col03 = st.columns(3)
    col01.metric("Final Invested", final_invested)
    col02.metric("Final Current", final_current_val)
    col03.metric("Profit", round(((final_current_val - final_invested) / final_invested) * 100, 2))

    col1, col2, col3 = st.columns(3)
    col1.metric("Total Invested", total_invested)
    col2.metric("Current Value", current_val)
    col3.metric("Profit", round(((current_val - total_invested) / total_invested) * 100, 2))

    st.dataframe(
        df_live,
        width="stretch"
    )

    col11, col12, col13 = st.columns(3)
    col11.metric("Total Invested", total_invested_trade)
    col12.metric("Current Value", current_val_trade_team)
    try:
        col13.metric("Profit", round(((current_val_trade_team - total_invested_trade) / total_invested_trade) * 100, 2))
    except:
        col13.metric("Profit", 0)

    st.dataframe(
        df_live_trade_team,
        width="stretch"
    )

    # =====================================================
    # EXIT SIGNALS
    # =====================================================
    exits = df_live[
        df_live["Action"] == "EXIT"
    ]

    if not exits.empty:
        st.error("🚨 Exit Signals")
        st.dataframe(exits)

    if not df_live_trade_team.empty:
        exits_trade = df_live_trade_team[
            df_live_trade_team["Action"] == "EXIT"
        ]
        st.error("🚨 Exit Signals")
        st.dataframe(exits_trade)

except Exception as e:
    exc_type, exc_obj, exc_tb = sys.exc_info()
    file_name = exc_tb.tb_frame.f_code.co_filename
    print(f"Exception [{exc_type.__name__}] in {file_name} at line {exc_tb.tb_lineno}: {e}")
    st.warning(f"Exception [{exc_type.__name__}] in {file_name} at line {exc_tb.tb_lineno}: {e}")

# =========================================================
# RISK OVERVIEW
# =========================================================
st.header("🧠 Risk Overview")

if 'df_live' in locals() and not df_live.empty:

    total_positions = (
        len(df_live)
        + len(df_live_trade_team)
    )

    exit_count = len(
        df_live[df_live["Action"] == "EXIT"]
    )

    if not df_live_trade_team.empty:
        exit_count += len(
            df_live_trade_team[
                df_live_trade_team["Action"] == "EXIT"
            ]
        )

    st.metric(
        "Total Positions",
        total_positions
    )

    st.metric(
        "Exit Signals",
        exit_count
    )

else:

    st.info("No active positions")

# =========================================================
# AUTO REFRESH
# =========================================================
st.caption(
    f"Auto refresh every {REFRESH} seconds"
)

time.sleep(REFRESH)

st.rerun()