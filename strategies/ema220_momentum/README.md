# EMA-220 Momentum Score

Scores every stock in a universe from 0 to 100 using trend, breakout and volume
conditions, then lists the best setups. It ranks stocks by how strong they look
rather than applying a strict pass/fail rule.

This folder used to be `OnePercent220Momentum/`. `score_scanner.py` was
`EMA200Crossed.py` in the repo root.

## Files

| File | Role |
|---|---|
| `dashboard.py` | Streamlit dashboard. Buttons scan **India** (`universes/nifty500.csv`) or **US** (`universes/snp.csv`) using 2 years of daily data |
| `score_scanner.py` | Lighter command-line version with a simpler score (India, nifty500). Prints stocks scoring > 65 |

## Dashboard score (`evaluate_conditions`)

| Weight | Condition |
|---|---|
| 25 | Breakout: close ≥ previous 252-day closing high |
| 15 | Within 20% of 52-week high |
| 15 | EMA20 > EMA50 |
| 15 | Volume > 20-day average |
| 5 each | Close > EMA20 · Close > EMA50 · SMA50 > SMA150 · Close > 1.25 × 52W low · CCI(20) slope up over 20 days |
| 2 each | SMA150 > EMA220 (long-term trend) · Close > SMA50 |
| 3 each | 2-day avg volume > 5-day avg · ATR% < 3 |

**High quality** setups score ≥ 70 and **medium** setups score ≥ 55. If no stock reaches 55, the
dashboard shows the top 10 and lists which conditions each one is missing.

## Command-line score (`score_scanner.py`)

Close > EMA50 (10) · Close > EMA20 (10) · EMA20 > EMA50 (20) · within 20% of 52W high (30) ·
ATR% < 3 (10) · CCI slope up (10) · volume > 20d avg (5) · 2d vol > 5d vol (5).

## How to run

From the repo root:

```bash
streamlit run strategies/ema220_momentum/dashboard.py
```

```bash
python strategies/ema220_momentum/score_scanner.py
```

## Notes

- The dashboard sleeps for one hour and then reruns (`time.sleep(3600)` at the bottom). The
  page stays busy during that hour.
- There are no entry/exit execution rules or backtest here. It is a screener only.
