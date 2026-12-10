"""Local cache of daily OHLCV downloads from yfinance, so repeated backtests don't re-download.

One CSV per ticker in data_cache/ (git-ignored), split/dividend-adjusted prices.
A cached file is reused while it is younger than `max_age_hours` and covers the
requested start date; otherwise the ticker is downloaded again and the file replaced.
Tickers that return no data are cached as an empty file, so they are not retried every run.
"""
import logging
import time
import pandas as pd
import yfinance as yf

from common.paths import ROOT

CACHE_DIR = ROOT / "data_cache"
logging.getLogger("yfinance").setLevel(logging.CRITICAL)  # hide per-ticker download errors


def _path(ticker):
    return CACHE_DIR / f"{ticker.replace('/', '_')}.csv"


def _read_fresh(ticker, start, max_age_hours):
    """Cached frame if it is recent enough and was downloaded from `start` or earlier, else None."""
    p, meta = _path(ticker), _path(ticker).with_suffix(".start")
    if not p.exists() or not meta.exists():
        return None
    if (time.time() - p.stat().st_mtime) / 3600 > max_age_hours:
        return None
    if pd.Timestamp(meta.read_text().strip()) > start:
        return None  # cache was made for a shorter history than we need now
    df = pd.read_csv(p, index_col=0, parse_dates=True)
    return df[df.index >= start] if not df.empty else df


def load_daily(tickers, start, end, max_age_hours=12, refresh=False, chunk=50):
    """Return ({ticker: daily OHLCV DataFrame}, n_from_cache, n_downloaded).

    Empty DataFrames mean "no data" for that ticker.
    """
    CACHE_DIR.mkdir(exist_ok=True)
    start = pd.Timestamp(start).normalize()
    out, missing = {}, []

    for t in tickers:
        df = None if refresh else _read_fresh(t, start, max_age_hours)
        if df is None:
            missing.append(t)
        else:
            out[t] = df

    for i in range(0, len(missing), chunk):
        batch = missing[i:i + chunk]
        raw = yf.download(batch, start=start, end=end, interval="1d", auto_adjust=True,
                          group_by="ticker", progress=False, threads=True)
        for t in batch:
            try:
                df = raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw
                df = df.dropna(subset=["Close"])
            except Exception:
                df = pd.DataFrame()
            df.to_csv(_path(t))
            _path(t).with_suffix(".start").write_text(start.strftime("%Y-%m-%d"))
            out[t] = df

    return out, len(tickers) - len(missing), len(missing)
