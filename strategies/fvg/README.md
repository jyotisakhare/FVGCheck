# Fair Value Gap (FVG) Scanner

Finds **Fair Value Gaps**: 3-candle price imbalances where price moved so fast
that candle 1 and candle 3 don't overlap. Bullish gaps are treated as potential
support zones to buy pullbacks into. It is a scanner with no backtest.

- **Bullish FVG**: candle 1 high < candle 3 low. The gap between them is the FVG.
- **Bearish FVG**: candle 1 low > candle 3 high.
- The 4th candle classifies the gap:
  - **broken** if it trades back below candle 1's high
  - **consolidating** if it stays inside the gap

## Files

| File | Role |
|---|---|
| `menu.py` | **Entry point.** Text menu to pick timeframe and direction |
| `fvg_scanner.py` | Detection (`check_good_bullish_fvg`, `check_bullish_fvg`, `check_stock_has_bearish_fvg`) and multi-timeframe drivers |
| `fvg_data.py` | `FVGData`: one detected gap (date, broken/consolidating flags, rank) |
| `stock_info.py` | Distance from 52-week high and institutional holding via `yf.Ticker().info` |
| `notes.md` | Manual notes and past observations (was `Results`) |

## Menu options

| # | Scan |
|---|---|
| 1 | Daily bullish ("good" FVG filter on). Daily hits are then re-scanned on **15-minute** candles |
| 2 | Weekly bullish. Weekly hits are then re-scanned on daily candles |
| 3 | Monthly bullish |
| 4 / 5 / 6 | Daily / weekly / monthly bearish |
| 7 | Hourly bullish |

Hits are sorted by distance from the 52-week high.

## Settings

Settings are in `common/watchlists.py`:

- `tickerGroup`: which hand-picked list to scan (`NIFTY250`, `MINE`, `FAV`, `UNDER500`, `RAVI`, `US`, `SINGLE`)
- `startDaily`/`startW`/`startM`/`startHr`: lookback windows for each timeframe
- `isGoodFVG`, `stockPriceThreashHold` (skip stocks priced above 15,000)

## How to run

From the repo root:

```bash
python strategies/fvg/menu.py
```

## Known issues (left unchanged)

- `stock_info.percentage_difference_52_week_high` passes its two values to `StockInfo` in the
  wrong order. As a result, "distance from 52W high" holds institutional holding and the other way round,
  so the sort is effectively by institutional holding.
- `get_tickers("ALL")` asks for a `NIFTY100` list that doesn't exist, so that part adds nothing.
- The menu prompt says "1-5", but options 1–8 exist.
