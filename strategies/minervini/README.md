# Minervini-style Momentum Breakout

Buys stocks breaking out to new 52-week highs in a strong uptrend, with rising
relative strength against the index and above-average volume. It follows
Mark Minervini's trend template and has separate rule sets for **India** and **US**.

This folder has three parts:

1. **Backtest engine**: replays the rules day by day over downloaded history.
2. **Screener dashboard**: runs the same entry rules on today's data and can email the hits.
3. **Live portfolio dashboards**: track open positions (from Google Sheets or CSV) against the exit rules.

## Files

| File | Role |
|---|---|
| `config.py` | All parameters: capital, max positions, `TOP_N` entries per day, `MARKET` (`INDIA`/`US`), filter and exit thresholds |
| `run.py` | **Backtest entry point.** Loads data, runs the engine, prints stats; past results are kept as comments at the bottom |
| `data.py` | Loads `data_ind/` or `data_us/` CSVs, adds indicators (EMA10/20/50/220, SMA20/150, weekly SMA20, ATR, 52W high) and RS vs `^NSEI` / `^GSPC` |
| `strategy.py` | Entry rules: `check_entry` (US) and `check_entry_india`, plus extra setups (`detect_vcp_breakout`, `check_200ema_touch_and_near_high`, `is_bull_snort_breakout`, `weekly_ema_cross`) |
| `features.py` | Relative strength (`RS = close / index close`) and the ranking score |
| `portfolio.py` | Position sizing (equal split of cash across free slots) and exit rules |
| `engine.py` | Daily loop: exits, then entries ranked by score, then equity snapshot |
| `metrics.py` | Scorecard: CAGR and yearly returns vs Nifty 50 / S&P 500, drawdown, Sharpe/Sortino/Calmar, beta, win rate, payoff, profit factor, exposure; writes `results/` |
| `dashboard.py` | **Screener** (Streamlit): momentum, small/mid cap, VCP, 200-EMA touch, single-stock check, "Push to mail" |
| `dashboard_live.py` | **Live portfolio** (Streamlit) read from Google Sheets `positions` / `positions_us` (`?user=gundu` uses `positions_gundu`) |
| `create_new_position.py` | Streamlit form that appends a trade to the Google Sheet |
| `ravi_dashboard_live.py` | Live portfolio read from the CSVs in `positions/` |
| `symbol_loader.py` | Universe loading for the dashboards and a cached `fetch_symbol` (1y daily data + indicators + weekly CMO) |
| `common/send_email.py` | (shared) Sends "Push to mail" results by Gmail SMTP; credentials come from `[email]` in secrets |
| `sheetutils.py` | Google Sheets connection (needs `gcp_service_account` in `.streamlit/secrets.toml`) |
| `positions/` | Manually kept position CSVs (legacy/backup of the Google Sheets) |
| `results/` | Backtest outputs: `trades_*.csv`, `equity_*.csv`, `yearly_*.csv`, `strategy_runs.csv`, `current_positions.csv` |

## Entry rules (summary)

Common to both markets: trend `Close > EMA50 > SMA150`, near or above the prior 252-day
closing high, and relative strength rising over `RS_LOOKBACK` days.

**US** (`check_entry`)
- Not overextended: `Close <= MAX_EXTENSION × EMA50`
- RS accelerating (now > mid-lookback > lookback)
- Liquidity ≥ $5M/day, `Close >= MIN_NEAR_HIGH × prior high`
- Breakout day volume ≥ `BREAKOUT_VOLUME_MULT × 20d avg` (pre-breakout ≥ 1.05×)
- Close in the top `BREAKOUT_STRENGTH` of the day's range

**India** (`check_entry_india`, stricter)
- A true breakout: `Close ≥ 1.03 × prior 252d closing high`, but not chasing (`≤ 1.06×` unless it is a "bull snort" volume thrust)
- RS ≥ 1.08 × RS `RS_LOOKBACK` days ago; EMA50 rising over 5 days
- Liquidity ≥ ₹2 Cr/day, volume ≥ 1.2× avg, close within 10% of the high
- Close above the 20-day high (no overhead supply) and an expansion candle (range ≥ 1.2× 10-day avg)

Candidates are ranked by `features.calculate_score`
(0.3·trend + 0.25·volume ratio + 0.2·proximity to high + 0.25·RS).
The engine buys the top `TOP_N` at the **next day's open**.

## Exit rules (as currently coded)

- **Primary exit for both markets: daily close below the weekly 20-SMA** (`"WSMA20 hit"`).
  In `portfolio.py`, `is_friday = True` makes this run every day in backtests.
- **US**: `check_exit` returns right after the weekly-SMA check, so the hard-stop, trailing and trend
  exits below it never run.
- **India**: after the weekly-SMA check it also applies a hard stop, a 3-day cool-off,
  trailing stops (`TRAIL_INITIAL` / `TRAIL_AFTER_PARTIAL`) and trend breaks (EMA50, EMA20<EMA50).
- Partial profit booking is commented out in `Portfolio.update`.

## How to run

All commands are run from the repo root.

**1. Download history** (needed for the backtest only):

```bash
python tools/download_history.py --market INDIA
```

```bash
python tools/download_history.py --market US
```

**2. Backtest.** Set `MARKET` in `config.py`, then:

```bash
python strategies/minervini/run.py
```

At the end it prints a scorecard for the config it ran:

- **Returns**: total, CAGR, benchmark CAGR (Nifty 50 for India, S&P 500 for US), excess CAGR, beta and correlation
- **Risk**: max drawdown with dates and recovery, volatility, Sharpe, Sortino, Calmar, worst day
- **Trades**: closed trades per year, win rate, avg win/loss and payoff, expectancy, profit factor,
  days held (winners vs losers), longest losing streak, share of profit from the top 10% of trades,
  best/worst trade, exits by reason
- **Exposure**: average positions held and % of capital invested
- **Yearly returns** vs the benchmark, and the open positions

Files written to `results/`: `trades_ind.csv`, `equity_ind.csv`, `yearly_ind.csv` (or `_us`),
`current_positions.csv`, and **`strategy_runs.csv`**, which gets one row per run (date, period,
config values and the key metrics), so you can compare configs and strategies side by side.
The benchmark comes through the shared `data_cache/` (see `common/price_cache.py`).

**3. Dashboards:** see the next section.

## Running the Streamlit apps locally

### One-time setup

Run these from the repo root (the folder that contains `strategies/` and `.streamlit/`).

1. Create a virtual environment and install the dependencies:

   ```bash
   python3 -m venv .venv
   ```

   ```bash
   source .venv/bin/activate
   ```

   ```bash
   pip install -r requirements.txt
   ```

2. Create your secrets file from the template, if `.streamlit/secrets.toml` doesn't exist yet:

   ```bash
   cp .streamlit/secrets.toml.example .streamlit/secrets.toml
   ```

   Fill in the sections the app you want to run needs (see the table below):
   - `[email]`: `sender`, `app_password` (a Gmail app password), and `recipients`. Used by
     "Push to mail".
   - `[gcp_service_account]`: paste the fields from the Google service-account JSON key.
     Share the Google Sheets `positions`, `positions_us` and `positions_gundu` with that
     account's `client_email` so it can open them.

   `secrets.toml` is git-ignored. Never commit it.

### Which app needs what

| App | Command | Needs |
|---|---|---|
| Screener | `streamlit run strategies/minervini/dashboard.py` | Internet only. `[email]` too if you use "Push to mail" |
| Live portfolio (Google Sheets) | `streamlit run strategies/minervini/dashboard_live.py` | `[gcp_service_account]` |
| Add a trade to the sheet | `streamlit run strategies/minervini/create_new_position.py` | `[gcp_service_account]` |
| Live portfolio (CSV) | `streamlit run strategies/minervini/ravi_dashboard_live.py` | The CSVs in `strategies/minervini/positions/` |

Each command opens the app at <http://localhost:8501>. Stop it with `Ctrl+C`.

### Tips

- **Start from the repo root.** Streamlit looks for `.streamlit/secrets.toml` in the folder you
  start it from. If you start it inside `strategies/minervini/`, the apps that need secrets will fail.
- **Live portfolio for another user:** open <http://localhost:8501/?user=gundu> to load the India
  positions from the `positions_gundu` sheet. The default is the `positions` sheet.
- **Run two apps at once** by giving the second one its own port:

  ```bash
  streamlit run strategies/minervini/dashboard_live.py --server.port 8502
  ```

- **Market:** each app has a Market dropdown (India/US) at the top. You don't need to change
  `config.py` for the dashboards. That setting only affects the backtest.
- **Data refresh:** price data is cached for 25 minutes. To get fresh prices sooner, press `C`
  (clear cache) and then `R` (rerun) in the browser.
- **Codespaces/devcontainer:** `dashboard_live.py` starts automatically on port 8501.

On Streamlit Cloud, paste the same content as `secrets.toml` into the app's **Settings → Secrets**.

## Known gaps

- `dashboard.py` "Check Small mid cap" also reads `nifty_mid_100.csv`, which is not in `universes/` yet.
  That part returns no symbols until you add the file.

## Exit strategy: design notes

### 🇮🇳 INDIA Exit Strategy (More Strict Early Control)

- **Hard Stop (always active)**
  - Exit if price falls below your stop loss (~10% below entry)

- **First 3 days → No exit (cool-off period)**
  - Trade is given time to work
  - No early exits

- **Day 3 to 5 → Breakout validation**
  - Exit if price drops below 97% of entry
  - Helps catch failed breakouts early

- **Trailing Stop (protect profits)**
  - Before partial profit:
    - Exit if price < 85% of highest price
  - After partial profit:
    - Exit if price < 90% of highest price

- **Trend Exit (after partial profit only)**
  - Exit if price falls below EMA50


### 🇺🇸 US Exit Strategy (Simpler, Trend-Following)

- **Hard Stop (always active)**
  - Exit if price < stop loss

- **No early breakout failure logic**
  - No 3–5 day rule
  - Trades are given more time

- **Trailing Stop (main exit driver)**
  - Before partial profit:
    - Exit if price < 85% of highest price
  - After partial profit:
    - Exit if price < 90% of highest price

- **Trend Exit (after partial profit only)**
  - Exit if price falls below EMA50


### 🔑 Key Differences

- **India**
  - Has early failure detection (3–5 day rule)
  - More defensive

- **US**
  - No early exit rules
  - More trend-following


### 🧠 Intuition

- India market = more volatile → stricter exits
- US market = smoother trends → flexible exits
