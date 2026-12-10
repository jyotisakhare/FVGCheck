import numpy as np
import pandas as pd
import yfinance as yf
import os
import streamlit as st

import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # repo root, for `common`
from common.universe import load_symbols
from common.indicators import chande_momentum_oscillator, latest_cmo  # re-exported for strategy/dashboards

MARKET_UNIVERSES = {
    "INDIA": "nifty500",
    "US": "snp",
}


def load_market_symbols(base_path=""):
    """{market: [symbols]} for the dashboards. base_path is kept for old callers."""
    return {market: load_symbols(name) for market, name in MARKET_UNIVERSES.items()}


def load_market_symbols_from_file(filename):
    """Symbols from a file in universes/ (e.g. "nifty_small_100.csv")."""
    return load_symbols(filename)


@st.cache_data(ttl=1500)
def fetch_symbol(symbol):
    try:
        df = yf.download(symbol, period="1y", interval="1d", progress=False)

        if df.empty:
            print(f"fetch_symbol failed for {symbol}")
            return None

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        df = df[["Open", "High", "Low", "Close", "Volume"]].copy()
        df = df.apply(pd.to_numeric, errors="coerce")
        df.dropna(inplace=True)

        # indicators
        df["EMA10"] = df["Close"].ewm(span=10).mean()
        df["EMA20"] = df["Close"].ewm(span=20).mean()
        df["EMA50"] = df["Close"].ewm(span=50).mean()
        df["SMA150"] = df["Close"].rolling(150).mean()
        df_temp = df.copy()
        # Clean weekly close series (drop any empty weeks)
        weekly_close = df["Close"].resample("W-FRI").last().dropna()
        weekly_sma20 = weekly_close.rolling(window=20).mean()

        # Reindex / map back to daily dataframe and forward fill
        df["Weekly_SMA20"] = weekly_sma20.reindex(df.index, method="ffill")
        # Calculate Weekly CMO directly on the clean weekly series (no duplicate days)
        df["Weekly_CMO"] = (
            round(latest_cmo(weekly_close, period=10), 0)
            if len(weekly_close) >= 9
            else 0.0
        )
        return df
    except Exception as e:
        print(f"fetch_symbol failed for {e}")
        return None

