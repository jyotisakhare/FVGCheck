"""Load stock universes (CSV files with a 'Symbol' column) from universes/."""
from pathlib import Path

import pandas as pd

from common.paths import UNIVERSES_DIR


def universe_path(name):
    """Resolve 'nifty500', 'nifty500.csv' or an explicit path to a CSV file."""
    p = Path(name)
    if p.suffix != ".csv":
        p = p.with_suffix(".csv")
    if p.is_absolute() or p.exists():
        return p
    return UNIVERSES_DIR / p.name


def load_symbols(name="nifty500"):
    """Return the unique, stripped symbols from a universe CSV ([] if missing)."""
    path = universe_path(name)
    if not path.exists():
        print(f"⚠️ Missing universe file: {path}")
        return []

    df = pd.read_csv(path)
    df.columns = [c.strip().lower() for c in df.columns]
    if "symbol" not in df.columns:
        raise ValueError(f"{path} must contain a 'Symbol' column")

    return df["symbol"].dropna().astype(str).str.strip().unique().tolist()
