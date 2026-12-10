# Quick Breakout Scanners

Two small command-line scanners for spotting **price breakouts** and **volatility
contraction (VCP)** in a watchlist. Both use about 3 months of daily data from Yahoo
Finance and print their results. There is no backtest.

## `breakout_scanner.py`: 50-day breakout with confirmations

Each stock gets **one point per signal** (0–4) on the latest candle:

| Signal | Condition |
|---|---|
| Price breakout | Close crosses above the 50-day high today (was at or below it yesterday) |
| Volume spike | Volume > 1.5 × 50-day average |
| RSI | RSI(14) > 60 |
| MACD | MACD(12,26) > signal(9) |

Stocks with at least one point are printed with the highest score first, followed by a list for each signal.
It scans the `MINE` watchlist from `common/watchlists.py`. To scan something else, change
`get_tickers("MINE")` at the bottom of the file.

## `vcp_contractions.py`: shrinking candles

Flags stocks whose **last 5 daily candle bodies (close − open) are each smaller than or equal
to the one before**. Shrinking candles like this often come before a breakout
(volatility contraction pattern). It also scans the `MINE` watchlist.

For a fuller VCP check (uptrend, weekly EMA alignment, 200-EMA touch, volume), use
`detect_vcp_breakout` in `strategies/minervini/strategy.py`. It runs from the Minervini screener's
"Check VCP contraction stocks" button.

## How to run

From the repo root:

```bash
python strategies/breakout_scanners/breakout_scanner.py
```

```bash
python strategies/breakout_scanners/vcp_contractions.py
```

`breakout_scanner.py` uses the `FVGData` class from `strategies/fvg/` to hold its scores.
