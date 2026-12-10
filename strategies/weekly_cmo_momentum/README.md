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
| `results/` | Scan outputs and `stock_backtest_portfolio.csv` / `stock_backtest_trades.csv` |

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

- **Universe**: `universes/nasdaq.csv` (set in the `__main__` block), 5 years, ₹/$500,000, up to 20
  equal-sized positions
- **Buy**: monthly CMO(10) > 25 **and** daily close > 50-day EMA
- **Sell**: monthly CMO(10) < -25. The log message says "weekly", but the rule uses the monthly value.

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

The Minervini screener also shows a weekly CMO column for each candidate (`symbol_loader.fetch_symbol`).
