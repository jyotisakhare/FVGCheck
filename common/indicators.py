"""Indicators shared by more than one strategy."""
import numpy as np
import pandas as pd


def latest_cmo(close, period: int = 10) -> float:
    """Chande Momentum Oscillator for the latest bar only (-100..100)."""
    recent = np.asarray(close[-(period + 1):], dtype=float)
    if len(recent) < period + 1:
        raise ValueError(f"Need at least {period + 1} prices, got {len(recent)}")

    diff = np.diff(recent)
    sum_up = diff[diff > 0].sum()
    sum_down = -diff[diff < 0].sum()

    total = sum_up + sum_down
    return 0.0 if total == 0 else float(100.0 * (sum_up - sum_down) / total)


def chande_momentum_oscillator(close, period: int = 10) -> float:
    """latest_cmo rounded to a whole number (as shown in scanners/dashboards)."""
    return round(latest_cmo(close, period), 0)


def cmo_series(prices: pd.Series, period: int = 10) -> pd.Series:
    """Rolling CMO for every bar (used by backtests)."""
    delta = prices.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    return ((gain - loss) / (gain + loss)) * 100
