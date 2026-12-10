import datetime

import pandas as pd
import yfinance as yf
from pathlib import Path
import numpy as np

import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # repo root, for `common`
from common.universe import load_symbols
from common.indicators import chande_momentum_oscillator

RESULTS_DIR = Path(__file__).resolve().parent / "results"

# Buy-rule settings, shared with breakout_backtest.py
NEAR_HIGH_PCT = 0.90            # close >= 90% of the 52-week high
MIN_AVG_WEEKLY_VOLUME = 500_000  # 20-week average weekly volume
LOOKBACK_WEEKS = 5              # previous N weeks must be below their prior 52W closing high


def weekly_breakout_signals(df_weekly, near_high_pct=NEAR_HIGH_PCT,
                            min_avg_weekly_volume=MIN_AVG_WEEKLY_VOLUME,
                            lookback_weeks=LOOKBACK_WEEKS):
    """Add the buy-rule columns to a weekly OHLCV frame, for every week.

    The scanner reads the last row; breakout_backtest.py uses every row, so both
    always apply exactly the same buy signal.
    """
    w = df_weekly.copy()
    close = w["Close"]

    # Conventional 52-week intraday high (weekly highs).
    w["52W_High"] = w["High"].rolling(window=52).max()
    # Highest weekly CLOSE of the prior 52 weeks; shifted to exclude the week being tested.
    w["Prior_52W_Closing_High"] = close.rolling(window=52).max().shift(1)
    w["Avg_Weekly_Vol"] = w["Volume"].rolling(20).mean()
    w["Weekly_Change_%"] = close.pct_change() * 100

    w["near_high"] = close >= near_high_pct * w["52W_High"]
    w["is_liquid"] = w["Avg_Weekly_Vol"] > min_avg_weekly_volume
    # Current close > prior 52-week maximum weekly close.
    w["fresh_breakout"] = close > w["Prior_52W_Closing_High"]
    # Each previous N weeks closed below its own preceding 52-week maximum weekly close.
    below = (close < w["Prior_52W_Closing_High"]).astype(float)
    w["previous_weeks_below"] = (
        pd.concat([below.shift(k) for k in range(1, lookback_weeks + 1)], axis=1)
        .fillna(0).astype(bool).all(axis=1)
    )
    w["buy_signal"] = (w["near_high"] & w["is_liquid"]
                       & w["fresh_breakout"] & w["previous_weeks_below"])
    return w


def scan_weekly_momentum(symbol):
    print(f"Scanning Weekly Momentum {symbol}")
    cmo_period = 10

    try:
        # Explicit adjustment setting for consistent results.
        df_daily = yf.download(
            symbol,
            period="2y",
            interval="1d",
            auto_adjust=False,
            progress=False,
        )

        if df_daily.empty or len(df_daily) < 300:
            return None

        # Clean multi-index columns for a single-symbol download.
        if isinstance(df_daily.columns, pd.MultiIndex):
            df_daily.columns = df_daily.columns.get_level_values(0)

        df_daily = df_daily.sort_index()

        # Resample to weekly close, high, low and total volume.
        df_weekly = df_daily.resample("W-FRI").agg({
            "Close": "last",
            "High": "max",
            "Low": "min",
            "Volume": "sum",
        }).dropna()

        if len(df_weekly) < 60:
            return None

        # Resample to month-end close for Monthly CMO.
        df_monthly = df_daily["Close"].resample("ME").last().dropna()

        df_weekly = weekly_breakout_signals(df_weekly)
        last = df_weekly.iloc[-1]

        current_close = float(last["Close"])
        prev_close_1 = float(df_weekly["Close"].iloc[-2])

        if prev_close_1 <= 0:
            return None

        weekly_change_pct = float(last["Weekly_Change_%"])
        high_52w = float(last["52W_High"])
        prior_closing_high = float(last["Prior_52W_Closing_High"])
        avg_vol = float(last["Avg_Weekly_Vol"])

        weekly_cmo = (
            chande_momentum_oscillator(df_weekly["Close"])
            if len(df_weekly) >= cmo_period + 1
            else np.nan
        )
        monthly_cmo = (
            chande_momentum_oscillator(df_monthly)
            if len(df_monthly) >= cmo_period + 1
            else np.nan
        )
        # Check price/volume filters (shared buy signal) before requesting metadata.
        if not last["buy_signal"]:
            return None

        # # NEW: Market cap between INR 2,000 and 50,000 crore.
        info = yf.Ticker(symbol).get_info()
        market_cap = info.get("marketCap")
        market_cap_cr = float(market_cap) / 10_000_000
        # currency = info.get("currency")
        #
        # # Prevent applying INR thresholds to USD or other currencies.
        # if currency != "INR":
        #     print(
        #         f"Skipping {symbol}: INR market-cap limits require "
        #         f"INR data; received {currency!r}."
        #     )
        #     return None
        #
        # if market_cap is None or pd.isna(market_cap):
        #     print(f"Skipping {symbol}: market cap unavailable.")
        #     return None
        #
        #
        # market_cap_ok = 2000 <= market_cap_cr <= 50000
        #
        # if not market_cap_ok:
        #     return None

        return {
            "Symbol": symbol,
            "Close": round(current_close, 2),
            "Weekly Change_%": round(weekly_change_pct, 2),
            "52W High": round(high_52w, 2),
            "DistanceFromHigh_%": round(
                ((current_close - high_52w) / high_52w) * 100,
                2,
            ),
            "Avg Weekly Vol": int(avg_vol),
            "Prior 52W Closing High": round(prior_closing_high, 2),
            "Market Cap (INR Cr)": round(market_cap_cr, 2),
            "Weekly CMO": chande_momentum_oscillator(df_weekly["Close"]),
            "Monthly CMO": monthly_cmo,
        }

    except Exception as e:
        print(f"Error scanning {symbol}: {e}")

    return None

def results_to_frame(results):
    """Matches as a DataFrame, strongest weekly gain first."""
    if not results:
        return pd.DataFrame()
    return pd.DataFrame(results).sort_values(
        by="Weekly Change_%",
        ascending=False,
    ).reset_index(drop=True)


def run_scan(universe="nifty500"):
    """Scan every symbol in universes/<universe>.csv; return the matching rows."""
    print("Running Weekly Momentum Scan...")

    symbols = load_symbols(universe)
    results = []

    for symbol in symbols:
        result = scan_weekly_momentum(symbol)

        # Only collect valid dictionaries.
        if isinstance(result, dict) and result:
            results.append(result)

    print(f"\nTotal symbols scanned: {len(symbols)}")
    print(f"Stocks matching filters: {len(results)}")
    return results


if __name__ == "__main__":
    # Command-line run. For the Streamlit app see app.py in this folder.
    df_results = results_to_frame(run_scan("nifty500"))  # or "snp", "nasdaq" ... (files in universes/)

    if not df_results.empty:
        filename = (
            f"weekly_momentum_results_"
            f"{datetime.datetime.now():%Y%m%d_%H%M%S}.csv"
        )

        RESULTS_DIR.mkdir(exist_ok=True)
        output_path = RESULTS_DIR / filename

        df_results.to_csv(
            output_path,
            index=False,
            encoding="utf-8-sig",
        )

        print(df_results.to_string(index=False))
        print(f"\nCSV saved to: {output_path}")

    else:
        print("No stocks matched the criteria. No CSV file created.")