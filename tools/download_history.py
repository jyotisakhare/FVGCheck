"""Download daily OHLCV history for a universe into data_ind/ or data_us/.

Used by the Minervini backtest (strategies/minervini/run.py), which reads these CSVs.

    python tools/download_history.py                         # India: nifty500 -> data_ind/
    python tools/download_history.py --market US             # US: snp -> data_us/
    python tools/download_history.py --universe nasdaq --market US --period 3y
"""
import argparse
import os
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `common`
from common.paths import DATA_IND, DATA_US
from common.universe import load_symbols

DEFAULT_UNIVERSE = {"INDIA": "nifty500", "US": "snp"}
SAVE_DIR = DATA_IND
PERIOD = "6y"


def clean_yahoo_df(df):
    try:
        # ===== HANDLE MULTI-INDEX =====
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        # ===== STANDARDIZE COLUMN NAMES =====
        df.columns = [col.strip().title() for col in df.columns]

        # Fix Adj Close → Close
        if "Adj Close" in df.columns:
            df["Close"] = df["Adj Close"]

        # Keep only required
        required = ["Open", "High", "Low", "Close", "Volume"]
        df = df[[col for col in required if col in df.columns]]

        # Ensure all required exist
        if len(df.columns) < 5:
            return None

        # ===== FORCE NUMERIC =====
        df = df.apply(pd.to_numeric, errors="coerce")

        # Drop bad rows
        df.dropna(inplace=True)

        return df

    except Exception as e:
        print("Cleaning error:", e)
        return None


def download_symbol(symbol):
    try:
        print(f"Downloading {symbol}...")

        df = yf.download(
            symbol,
            period=PERIOD,
            interval="1d",
            auto_adjust=False,
            progress=False
        )

        if df.empty:
            print(f"❌ No data: {symbol}")
            return

        df = clean_yahoo_df(df)

        if df is None or len(df) < 300:
            print(f"❌ Skipped (bad data): {symbol}")
            return

        # ===== SAVE CLEAN CSV =====
        df.reset_index(inplace=True)
        df.rename(columns={"Date": "Date"}, inplace=True)

        save_path = os.path.join(SAVE_DIR, f"{symbol}.csv")
        df.to_csv(save_path, index=False)

        print(f"✅ Saved: {symbol}")

    except Exception as e:
        print(f"❌ Error {symbol}: {e}")


def run_download(universe, save_dir):
    global SAVE_DIR
    SAVE_DIR = save_dir
    os.makedirs(SAVE_DIR, exist_ok=True)

    symbols = load_symbols(universe)
    print(f"Downloading {len(symbols)} symbols from {universe} into {SAVE_DIR}")
    for symbol in symbols:
        download_symbol(symbol)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--market", choices=["INDIA", "US"], default="INDIA")
    parser.add_argument("--universe", help="file in universes/ (default: nifty500 for INDIA, snp for US)")
    parser.add_argument("--period", default=PERIOD, help="yfinance period, e.g. 6y, 2y")
    args = parser.parse_args()

    PERIOD = args.period
    run_download(args.universe or DEFAULT_UNIVERSE[args.market],
                 DATA_US if args.market == "US" else DATA_IND)
