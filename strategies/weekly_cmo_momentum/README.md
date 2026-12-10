# Weekly Breakout + Chande Momentum (CMO)

Momentum on higher timeframes. It looks for stocks making a fresh **52-week
closing-high breakout on the weekly chart**, and uses the **Chande Momentum
Oscillator** (CMO, range -100 to +100) on weekly and monthly closes to measure
momentum.

## Files

| File | Role |
|---|---|
| `weekly_breakout_scanner.py` | Weekly scan of a universe (was `minervini/hitesh_filter.py`). Saves the matches to `results/weekly_momentum_results_<timestamp>.csv` |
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

To scan a different universe, change `load_symbols("nifty500")` near the bottom of the file
to `"snp"`, `"nasdaq"` or another file in `universes/`.

## CMO backtest: rules

- **Universe**: `universes/nasdaq.csv` (set in the `__main__` block), 5 years, ₹/$500,000, up to 20
  equal-sized positions
- **Buy**: monthly CMO(10) > 25 **and** daily close > 50-day EMA
- **Sell**: monthly CMO(10) < -25. The log message says "weekly", but the rule uses the monthly value.

## How to run

From the repo root:

```bash
python strategies/weekly_cmo_momentum/weekly_breakout_scanner.py
```

```bash
python strategies/weekly_cmo_momentum/cmo_backtest.py
```

The Minervini screener also shows a weekly CMO column for each candidate (`symbol_loader.fetch_symbol`).
