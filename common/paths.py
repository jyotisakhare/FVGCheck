"""Project-wide paths, resolved from this file so scripts work from any folder."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

UNIVERSES_DIR = ROOT / "universes"   # stock lists (one "Symbol" column per CSV)
DATA_IND = ROOT / "data_ind"         # downloaded daily OHLCV for India (git-ignored)
DATA_US = ROOT / "data_us"           # downloaded daily OHLCV for US (git-ignored)
