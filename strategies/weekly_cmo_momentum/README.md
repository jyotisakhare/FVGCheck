# Weekly Breakout + Chande Momentum (CMO)

Momentum on higher timeframes. It looks for stocks making a fresh **52-week
closing-high breakout on the weekly chart**, and uses the **Chande Momentum
Oscillator** (CMO, range -100 to +100) on weekly and monthly closes to measure
momentum.

## Files

| File | Role |
|---|---|
| `app.py` | **Streamlit app**: pick a universe file, run the scan, view results, download CSV, push to mail |
| `weekly_breakout_scanner.py` | Scan logic (was `minervini/hitesh_filter.py`). Run it directly for a command-line scan, which saves the matches to `results/weekly_momentum_results_<timestamp>.csv` |
| `cmo_backtest.py` | Backtest of a monthly-CMO trend-following rule over N years (`CMOBacktester`) |
| `breakout_backtest.py` | Weekly backtest of the breakout scanner rules (`WeeklyBreakoutBacktester`) |
| `results/` | Scan outputs, `stock_backtest_*.csv` (CMO backtest) and `breakout_backtest_<universe>_<fill>_*.csv` |

The CMO calculation is shared and lives in `common/indicators.py`.

## Weekly breakout scan: rules

Daily data is resampled to weekly bars (weeks end on Friday). A stock passes when **all** of these hold:

- This week's close > the **prior** 52-week highest weekly close (a fresh breakout)
- Each of the previous 5 weeks closed **below** its own prior 52-week closing high, so the breakout is new
  rather than an extended run
- Close ≥ 90% of the 52-week high
- 20-week average weekly volume > 500,000

The output also shows weekly % change, distance from the high, market cap (₹ Cr), and **weekly
and monthly CMO(10)**. Results are sorted by weekly % change.

In the app, choose the universe from the dropdown. For the command-line run, change
`run_scan("nifty500")` at the bottom of the file to `"snp"`, `"nasdaq"` or another file in `universes/`.

## CMO backtest: rules

- **Universe**: `universes/nasdaq.csv` (set in the `__main__` block), 5 years, ₹/$500,000, up to 20 positions
- **Buy**: monthly CMO(10) > 25 **and** daily close > 50-day EMA
- **Sell**: monthly CMO(10) < -25 **or** the weekly close < 10-week moving average
- **Execution**: signals on the day's close, filled at the **next day's open**
- **Sizing**: each new position = current equity / 20 (capped at cash), so it compounds
- **Stats**: closed trades and still-open positions (marked to market) are reported separately
- **Data**: loaded through the same `data_cache/` as the breakout backtest (reused for 12 hours);
  call `fetch_data(refresh=True)` to force a fresh download

## Weekly breakout backtest: rules

Everything runs on weekly bars; trades happen only once a week, decided on the weekly close.

- **Buy**: the same four scanner rules above, checked on each weekly close. Both files call one
  shared function, `weekly_breakout_signals()` in `weekly_breakout_scanner.py` (thresholds in
  `NEAR_HIGH_PCT`, `MIN_AVG_WEEKLY_VOLUME`, `LOOKBACK_WEEKS`), so a rule change there applies to
  the scanner, the app and the backtest together. At most **3 new stocks
  per week** (`--max-buys`), picking the biggest weekly % gains, and only while slots are free.
- **Optional entry filters** (off by default):
  - `--min-cmo 0`: only buy if monthly CMO(10) > 0
  - `--regime`: only buy while the index (Nifty 50 / S&P 500) is above its 40-week MA
  - `--trend`: only buy stocks above a rising 40-week MA
  - `--rank rs26`: pick the 3 weekly buys by 26-week return instead of weekly % gain
- **Sell**: weekly close < N-week moving average (`--exit-ma`, default 25) **or** monthly CMO(10) < -25
  (last completed month)
- **Fill**: `--fill next_open` (default) = next week's Monday open; `--fill close` = the signal week's Friday close
- **Sizing**: up to 20 positions, each = current equity / 20 (compounding)
- **Data**: split/dividend-adjusted prices, with about 16 months of extra history so the 52-week
  highs and monthly CMO are ready from the first backtest week
- **Output**: a scorecard at the end (returns vs Nifty 50 / S&P 500, drawdown, Sharpe, Sortino,
  Calmar, win rate, payoff, expectancy, profit factor, exposure, yearly returns, open positions) and
  three CSVs in `results/`: `breakout_backtest_<universe>_<fill>_portfolio.csv` (weekly equity),
  `_trades.csv` (closed trades) and `_open_positions.csv` (positions still open, marked to market)
- **Data cache**: daily prices are saved per ticker in `data_cache/` at the repo root (git-ignored,
  shared by all universes) and reused for 12 hours (`--cache-hours`), so a re-run takes seconds
  instead of re-downloading. `--refresh` forces a fresh download. Delete the folder to clear it.
- Optional `--cost 0.1` for 0.1% cost per side. The scanner's market-cap filter is not applied
  (no point-in-time market caps), and the universe is today's index members (survivorship bias).

## How to run

From the repo root.

**Streamlit app**, recommended:

```bash
streamlit run strategies/weekly_cmo_momentum/app.py
```

1. Choose a universe file. Every CSV in `universes/` is listed.
2. Press **Run scan**. It downloads in parallel, so a full Nifty 500 scan takes about 30 seconds.
3. Review the results table. It has weekly change, distance from the 52-week high, market cap
   (₹ Cr for India, $B for US), CMO bars and a chart link.
4. Use **Download CSV**, or **Push to mail** to email the table to the recipients in the `[email]`
   section of `.streamlit/secrets.toml`. These are the same settings the Minervini screener uses;
   see the "Running the Streamlit apps locally" section in `strategies/minervini/README.md`.

**Command line:**

```bash
python strategies/weekly_cmo_momentum/weekly_breakout_scanner.py
```

```bash
python strategies/weekly_cmo_momentum/cmo_backtest.py
```

```bash
python strategies/weekly_cmo_momentum/breakout_backtest.py --universe nifty500 --years 5
```

```bash
python strategies/weekly_cmo_momentum/breakout_backtest.py --universe nifty500 --cost 0.1 --exit-ma 15 --min-cmo 0
```

The Minervini screener also shows a weekly CMO column for each candidate (`symbol_loader.fetch_symbol`).
