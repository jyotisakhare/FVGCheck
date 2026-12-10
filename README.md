# Swing Trading Strategies

Research code for scanning, backtesting and tracking swing-trading setups in
**Indian (NSE)** and **US** stocks. Prices come from Yahoo Finance (`yfinance`).

Each strategy is in its own folder under `strategies/` and has its own README.
Code shared by several strategies is in `common/`.

## Folder layout

```
.
├── common/                     shared helpers (use these, don't copy them)
│   ├── paths.py                repo paths: universes/, data_ind/, data_us/
│   ├── universe.py             load_symbols("nifty500") -> list of tickers
│   ├── indicators.py           shared indicators (Chande Momentum Oscillator)
│   ├── price_cache.py          load_daily(): yfinance downloads cached in data_cache/ (both weekly backtests)
│   ├── send_email.py           Gmail "Push to mail" + HTML table for results
│   ├── streamlit_utils.py      auto_refresh(): non-blocking page refresh for the apps
│   └── watchlists.py           hand-picked ticker lists + date windows (FVG / breakout scanners)
├── universes/                  stock lists, one "Symbol" column per CSV
│   ├── nifty500.csv  nifty200.csv  nifty_small_100.csv   (India, ".NS" suffix)
│   └── snp.csv  nasdaq.csv                               (US)
├── tools/
│   └── download_history.py     download daily OHLCV into data_ind/ or data_us/
├── strategies/
│   ├── minervini/              Minervini-style breakout: backtest + Streamlit screener + live portfolio
│   ├── ema220_momentum/        score-based momentum dashboard (EMA20/50/220, 52W high, CCI, ATR)
│   ├── weekly_cmo_momentum/    weekly 52-week-closing-high breakout scan + breakout and CMO backtests
│   ├── fvg/                    Fair Value Gap (3-candle imbalance) scanner, multi-timeframe
│   └── breakout_scanners/      quick CLI scanners: 50-day breakout (RSI/MACD/volume) and VCP
├── streamlit_app.py            launcher: one Streamlit app linking to every app below
├── data_ind/  data_us/         downloaded price history (git-ignored, made by tools/download_history.py)
├── data_cache/                 backtest download cache (git-ignored, made by common/price_cache.py)
└── requirements.txt
```

## Setup

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

## All Streamlit apps in one place

```bash
streamlit run streamlit_app.py
```

This opens a home page listing every Streamlit app in the project, each with a short description.
The sidebar switches between them:

| Page | App file |
|---|---|
| Momentum Screener | `strategies/minervini/dashboard.py` |
| Live Portfolio (Google Sheets) | `strategies/minervini/dashboard_live.py` |
| Add Trade | `strategies/minervini/create_new_position.py` |
| Live Portfolio (CSV) | `strategies/minervini/ravi_dashboard_live.py` |
| Weekly Breakout Scanner | `strategies/weekly_cmo_momentum/app.py` |
| EMA-220 Momentum Score | `strategies/ema220_momentum/dashboard.py` |

Each app still runs on its own with `streamlit run <file>`. To add a new app to the launcher, add a
line to `APPS` in `streamlit_app.py`. On Streamlit Cloud, set the main file to `streamlit_app.py`
to deploy them all as one site. The Live Portfolio page is then at `/live-portfolio`, so use
`/live-portfolio?user=gundu` for that sheet.

## Which strategy does what

| Strategy | Type | Market | How to run (from the repo root) |
|---|---|---|---|
| [minervini](strategies/minervini/README.md) | backtest, screener, live portfolio | India + US | `python strategies/minervini/run.py`, `streamlit run strategies/minervini/dashboard.py` |
| [ema220_momentum](strategies/ema220_momentum/README.md) | scored screener | India + US | `streamlit run strategies/ema220_momentum/dashboard.py` |
| [weekly_cmo_momentum](strategies/weekly_cmo_momentum/README.md) | weekly scan app + backtest | India / US | `streamlit run strategies/weekly_cmo_momentum/app.py` |
| [fvg](strategies/fvg/README.md) | pattern scanner | India | `python strategies/fvg/menu.py` |
| [breakout_scanners](strategies/breakout_scanners/README.md) | pattern scanners | India | `python strategies/breakout_scanners/breakout_scanner.py` |

Scripts work from any folder: each one puts the repo root on `sys.path`, so
`common` can be imported, and finds files relative to its own location.

## Conventions

- **Stock lists**: put a CSV with a `Symbol` column in `universes/` and load it with
  `common.universe.load_symbols("name")`. Don't keep copies of the CSV in strategy folders.
- **Outputs**: each strategy writes its generated CSVs (trades, equity curves, scan
  results) to its own `results/` folder.
- **Shared logic**: if two strategies need the same indicator or loader, put it in `common/`.
- **Secrets**: Google service-account credentials go in `.streamlit/secrets.toml`
  (`gcp_service_account`), which should never be committed.

## Adding a new strategy

1. Create `strategies/<name>/` with a `README.md` that covers the idea, entry and exit rules,
   how to run it, and its outputs.
2. At the top of each entry script, before any `common` import, add:
   ```python
   import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
   ```
3. Use `common.universe.load_symbols(...)` for tickers and write outputs to `strategies/<name>/results/`.
4. Add a row to the table above.
