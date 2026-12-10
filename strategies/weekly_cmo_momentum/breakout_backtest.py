"""
Weekly backtest of the weekly_breakout_scanner rules.

Everything runs on weekly bars (weeks end Friday). Signals are decided on the
weekly close; trades only happen once a week:
  - fill="next_open" (default): fill at the next week's first open (Monday open)
  - fill="close": fill at the signal week's close (assumes you trade at Friday's close)

Entry (all must hold on the week's close). The rules come straight from
weekly_breakout_scanner.weekly_breakout_signals, so the backtest and the scanner
always use the same buy signal:
  - close > prior 52-week highest weekly close        (fresh breakout)
  - each of the previous 5 weeks closed below its own prior 52-week closing high
  - close >= 90% of the 52-week high (weekly highs)
  - 20-week average weekly volume > 500,000
Optional extra entry filters (off by default):
  - min_monthly_cmo  (--min-cmo 0): monthly CMO(10) must be above this value
  - regime           (--regime):    benchmark index (Nifty 50 / S&P 500) above its 40-week MA
  - trend            (--trend):     stock above its 40-week MA and that MA rising (vs 4 weeks ago)
At most `max_new_per_week` (default 3) new stocks are bought per week, ranked by
  - rank="weekly" (default): strongest weekly % gain (as the scanner sorts its output)
  - rank="rs26" (--rank rs26): strongest 26-week return (relative strength)

Exit (on the week's close):
  - weekly close < `exit_ma_weeks`-week moving average (--exit-ma, default 25)   OR
  - monthly CMO(10) < -25 (last completed month)

Sizing: up to `portfolio_size` positions, each = current equity / portfolio_size
(capped at cash), so position size compounds.

Run:  python strategies/weekly_cmo_momentum/breakout_backtest.py --universe nifty500 --years 5
"""
import argparse
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # repo root, for `common`
from common.universe import load_symbols
from common.indicators import cmo_series
from common.price_cache import load_daily
from weekly_breakout_scanner import (weekly_breakout_signals, NEAR_HIGH_PCT,
                                     MIN_AVG_WEEKLY_VOLUME, LOOKBACK_WEEKS)

RESULTS_DIR = Path(__file__).resolve().parent / "results"

WARMUP_DAYS = 500  # extra history so 52W highs, the 5-week lookback and monthly CMO are ready on day one


class WeeklyBreakoutBacktester:
    def __init__(self, tickers, years=4, initial_capital=500000, portfolio_size=20,
                 fill="next_open", exit_ma_weeks=25, exit_monthly_cmo=-25,
                 near_high_pct=NEAR_HIGH_PCT, min_avg_weekly_volume=MIN_AVG_WEEKLY_VOLUME,
                 lookback_weeks=LOOKBACK_WEEKS,
                 cost_pct=0.0, max_new_per_week=3,
                 min_monthly_cmo=None, regime=False, trend=False, rank="weekly",
                 regime_ma_weeks=40, trend_ma_weeks=40):
        self.tickers = tickers
        self.years = years
        self.initial_capital = initial_capital
        self.portfolio_size = portfolio_size
        assert fill in ("next_open", "close")
        self.fill = fill
        self.exit_ma_weeks = exit_ma_weeks
        self.exit_monthly_cmo = exit_monthly_cmo
        self.near_high_pct = near_high_pct
        self.min_avg_weekly_volume = min_avg_weekly_volume
        self.lookback_weeks = lookback_weeks
        self.cost_pct = cost_pct  # per side, e.g. 0.001 = 0.1%
        self.max_new_per_week = max_new_per_week
        assert rank in ("weekly", "rs26")
        self.min_monthly_cmo = min_monthly_cmo  # None = no CMO entry filter
        self.regime = regime
        self.trend = trend
        self.rank = rank
        self.regime_ma_weeks = regime_ma_weeks
        self.trend_ma_weeks = trend_ma_weeks
        self.regime_ok = None  # weekly bool Series: index above its MA

        self.end_date = datetime.now()
        self.start_date = self.end_date - timedelta(days=365 * years)

        self.data = {}            # {ticker: weekly DataFrame with signals}
        self.cash = initial_capital
        self.portfolio = {}       # {ticker: {shares, entry_price, entry_date, cost, last_price}}
        self.trades = []          # BUY rows + closed SELL rows (one SELL row = one round trip)
        self.open_positions = []  # still-open positions marked to market at the end
        self.history = []         # weekly equity
        self.benchmark = None     # (name, weekly close Series)

    # ------------------------------------------------------------------ data
    def fetch_data(self, refresh=False, max_age_hours=12):
        """Daily data from the local cache (data_cache/), downloading only what is missing or stale."""
        start = self.start_date - timedelta(days=WARMUP_DAYS)
        bench = "^NSEI" if sum(t.endswith(".NS") for t in self.tickers) > len(self.tickers) / 2 else "^GSPC"
        print(f"Loading {len(self.tickers)} tickers ...", flush=True)
        daily, cached, downloaded = load_daily(self.tickers + [bench], start, self.end_date,
                                               max_age_hours=max_age_hours, refresh=refresh)

        # Benchmark: for comparison and for the market-regime filter (uses warm-up history,
        # so the 40-week MA is ready from the first backtest week).
        b = daily.get(bench, pd.DataFrame())
        if not b.empty:
            bw = b["Close"].resample("W-FRI").last().dropna()
            self.regime_ok = bw > bw.rolling(self.regime_ma_weeks).mean()
            self.benchmark = ({"^NSEI": "Nifty 50", "^GSPC": "S&P 500"}[bench],
                              bw[bw.index >= pd.Timestamp(self.start_date)])
        elif self.regime:
            print("⚠️ No benchmark data - regime filter disabled")
            self.regime = False

        for t in self.tickers:
            try:
                weekly = self._weekly_signals(daily[t])
                if weekly is not None:
                    self.data[t] = weekly
            except Exception:
                pass
        print(f"Data ready: {cached} from cache, {downloaded} downloaded | "
              f"{len(self.data)} of {len(self.tickers)} tickers usable "
              f"({len(self.tickers) - len(self.data)} skipped: too little history or no data)")

    def _weekly_signals(self, daily):
        if len(daily) < 300:
            return None
        daily = daily.sort_index()

        w = daily.resample("W-FRI").agg({
            "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum",
        }).dropna()
        first_day = daily.index.to_series().resample("W-FRI").first()
        w["first_day"] = first_day.reindex(w.index)
        # Drop the current, unfinished week.
        if len(w) and daily.index[-1] < w.index[-1] and daily.index[-1].weekday() < 4:
            w = w.iloc[:-1]
        if len(w) < 60:
            return None

        # Buy signal: exactly the scanner's rules (weekly_breakout_scanner.weekly_breakout_signals)
        w = weekly_breakout_signals(w, self.near_high_pct, self.min_avg_weekly_volume,
                                    self.lookback_weeks)
        close = w["Close"]

        # Monthly CMO from completed month-end closes, carried forward to each week.
        monthly = daily["Close"].resample("ME").last().dropna()
        mcmo = cmo_series(monthly, 10)
        w["monthly_cmo"] = mcmo.reindex(w.index, method="ffill")

        # Optional extra entry filters on top of the scanner's buy signal
        entry = w["buy_signal"].copy()
        if self.min_monthly_cmo is not None:
            entry &= w["monthly_cmo"] > self.min_monthly_cmo
        if self.regime and self.regime_ok is not None:
            entry &= self.regime_ok.reindex(w.index).fillna(False).astype(bool)
        if self.trend:
            tma = close.rolling(self.trend_ma_weeks).mean()
            entry &= (close > tma) & (tma > tma.shift(4))
        w["entry"] = entry
        w["change_pct"] = close.pct_change(26) * 100 if self.rank == "rs26" else w["Weekly_Change_%"]
        w["ma"] = close.rolling(self.exit_ma_weeks).mean()

        exit_ma = close < w["ma"]
        exit_cmo = w["monthly_cmo"] < self.exit_monthly_cmo
        w["exit_reason"] = np.where(exit_ma, f"Weekly close < {self.exit_ma_weeks}W MA",
                                    np.where(exit_cmo, f"Monthly CMO < {self.exit_monthly_cmo}", ""))
        w["next_open"] = w["Open"].shift(-1)
        w["next_date"] = w["first_day"].shift(-1)  # actual first trading day of next week

        return w[w.index >= pd.Timestamp(self.start_date)]

    # ------------------------------------------------------------- execution
    def _price(self, ticker, week, field="Close"):
        df = self.data[ticker]
        if week not in df.index:
            return None
        v = df.at[week, field]
        return None if pd.isna(v) else float(v)

    def _mark(self, ticker, week):
        p = self._price(ticker, week)
        if p is not None:
            self.portfolio[ticker]["last_price"] = p
        return self.portfolio[ticker]["last_price"]

    def equity(self, week):
        return self.cash + sum(pos["shares"] * self._mark(t, week) for t, pos in self.portfolio.items())

    def _fill_price(self, ticker, week):
        """Price and date at which an order decided on `week`'s close is filled."""
        if self.fill == "close":
            return self._price(ticker, week), week
        p = self._price(ticker, week, "next_open")
        d = self.data[ticker].at[week, "next_date"] if week in self.data[ticker].index else None
        return p, d

    def _record(self, ticker, date, price, rtype, reason):
        pos = self.portfolio[ticker]
        value = pos["shares"] * price * (1 - self.cost_pct)
        pnl = value - pos["cost"]
        return {
            "Date": date, "Type": rtype, "Ticker": ticker, "Price": round(price, 4),
            "Shares": pos["shares"], "Value": value,
            "Entry_Date": pos["entry_date"], "Entry_Price": pos["entry_price"],
            "P&L": pnl, "P&L_%": pnl / pos["cost"] * 100,
            "Weeks_Held": round((date - pos["entry_date"]).days / 7),
            "Exit_Reason": reason,
        }

    def sell(self, ticker, week, reason):
        price, date = self._fill_price(ticker, week)
        if price is None or pd.isna(date):
            return False  # no next bar (end of data / halted) - try again next week
        rec = self._record(ticker, date, price, "SELL", reason)
        self.cash += rec["Value"]
        self.trades.append(rec)
        del self.portfolio[ticker]
        return True

    def buy(self, ticker, week, target):
        price, date = self._fill_price(ticker, week)
        if price is None or pd.isna(date):
            return
        cost = min(target, self.cash)
        if cost < 0.5 * target:
            return
        shares = cost * (1 - self.cost_pct) / price
        self.portfolio[ticker] = {"shares": shares, "entry_price": price, "entry_date": date,
                                  "cost": cost, "last_price": price}
        self.cash -= cost
        self.trades.append({"Date": date, "Type": "BUY", "Ticker": ticker, "Price": round(price, 4),
                            "Shares": shares, "Value": cost})

    def run_backtest(self):
        if not self.data:
            print("No data loaded - run fetch_data() first.")
            return
        weeks = sorted(set().union(*(df.index for df in self.data.values())))

        for week in weeks:
            # 1) Exits decided on this week's close
            for t in list(self.portfolio):
                df = self.data[t]
                if week in df.index and df.at[week, "exit_reason"]:
                    self.sell(t, week, df.at[week, "exit_reason"])

            # 2) Entries decided on this week's close, strongest weekly gain first
            slots = self.portfolio_size - len(self.portfolio)
            if slots > 0:
                cands = [(df.at[week, "change_pct"], t) for t, df in self.data.items()
                         if t not in self.portfolio and week in df.index and df.at[week, "entry"]]
                cands.sort(reverse=True)
                target = self.equity(week) / self.portfolio_size
                for _, t in cands[:min(slots, self.max_new_per_week)]:
                    self.buy(t, week, target)

            eq = self.equity(week)
            self.history.append({"Date": week, "Portfolio_Value": eq, "Cash": self.cash,
                                 "Positions": len(self.portfolio),
                                 "Invested_%": (1 - self.cash / eq) * 100 if eq else 0})

        last = weeks[-1]
        self.open_positions = [self._record(t, last, self._mark(t, last), "OPEN", "Open (marked to market)")
                               for t in self.portfolio]

    # --------------------------------------------------------------- results
    def describe(self):
        """One line with the settings that shape the result."""
        parts = [f"exit < {self.exit_ma_weeks}W MA", f"fill {self.fill}",
                 f"{self.portfolio_size} slots", f"max {self.max_new_per_week} buys/wk",
                 f"rank {self.rank}"]
        if self.min_monthly_cmo is not None:
            parts.append(f"monthly CMO > {self.min_monthly_cmo:g}")
        if self.regime:
            parts.append(f"regime (index > {self.regime_ma_weeks}W MA)")
        if self.trend:
            parts.append(f"trend (> rising {self.trend_ma_weeks}W MA)")
        if self.cost_pct:
            parts.append(f"cost {self.cost_pct * 100:g}%/side")
        return ", ".join(parts)

    @staticmethod
    def _max_drawdown(eq):
        dd = eq / eq.cummax() - 1
        trough = dd.idxmin()
        peak = eq.loc[:trough].idxmax()
        rec = eq.loc[trough:][eq.loc[trough:] >= eq.loc[peak]]
        recovered = rec.index[0] if len(rec) else None
        return dd.min() * 100, peak, trough, recovered

    @staticmethod
    def _cagr(eq):
        yrs = (eq.index[-1] - eq.index[0]).days / 365.25
        return ((eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1) * 100 if yrs > 0 else 0.0

    def print_results(self):
        if not self.history:
            print("No results.")
            return
        hist = pd.DataFrame(self.history).set_index("Date")
        eq = hist["Portfolio_Value"]
        rets = eq.pct_change().dropna()
        yrs = (eq.index[-1] - eq.index[0]).days / 365.25
        cagr = self._cagr(pd.concat([pd.Series([self.initial_capital], index=[eq.index[0]]), eq.iloc[1:]]))
        vol = rets.std() * np.sqrt(52) * 100
        sharpe = rets.mean() / rets.std() * np.sqrt(52) if rets.std() > 0 else 0
        downside = rets[rets < 0].std()
        sortino = rets.mean() / downside * np.sqrt(52) if downside > 0 else 0
        mdd, peak, trough, recovered = self._max_drawdown(eq)
        calmar = cagr / abs(mdd) if mdd else 0

        closed = pd.DataFrame([t for t in self.trades if t["Type"] == "SELL"])
        line = "-" * 62

        print("\n" + "=" * 62)
        print(" WEEKLY BREAKOUT STRATEGY SCORECARD")
        print("=" * 62)
        print(f" Settings              {self.describe()}")
        print(f" Period                {eq.index[0]:%d %b %Y} -> {eq.index[-1]:%d %b %Y} ({yrs:.1f} yrs)")
        print(f" Capital               {self.initial_capital:,.0f} -> {eq.iloc[-1]:,.0f}")

        print(line + "\n RETURNS")
        print(f"  Total return         {(eq.iloc[-1] / self.initial_capital - 1) * 100:8.1f}%")
        print(f"  CAGR                 {cagr:8.1f}%")
        bench_eq = None
        if self.benchmark is not None:
            bname, b = self.benchmark
            b = b[(b.index >= eq.index[0]) & (b.index <= eq.index[-1])]
            if len(b) > 1:
                bench_eq = b
                bdd = self._max_drawdown(b)[0]
                print(f"  {bname} CAGR".ljust(23) + f"{self._cagr(b):8.1f}%   (max DD {bdd:.1f}%)")
                print(f"  Excess vs {bname}".ljust(23) + f"{cagr - self._cagr(b):8.1f}% per year")

        print(line + "\n RISK")
        rec_txt = f"recovered {recovered:%b %Y}" if recovered is not None else "not yet recovered"
        print(f"  Max drawdown         {mdd:8.1f}%   ({peak:%b %Y} -> {trough:%b %Y}, {rec_txt})")
        print(f"  Volatility (annual)  {vol:8.1f}%")
        print(f"  Sharpe               {sharpe:8.2f}")
        print(f"  Sortino              {sortino:8.2f}")
        print(f"  Calmar (CAGR / DD)   {calmar:8.2f}")
        print(f"  Worst week           {rets.min() * 100:8.1f}%")

        if not closed.empty:
            pct = closed["P&L_%"]
            win, loss = pct[pct > 0], pct[pct <= 0]
            pf = closed.loc[closed["P&L"] > 0, "P&L"].sum() / -closed.loc[closed["P&L"] < 0, "P&L"].sum()
            streak = max_streak = 0
            for p_ in pct:
                streak = streak + 1 if p_ <= 0 else 0
                max_streak = max(max_streak, streak)
            best, worst = closed.loc[pct.idxmax()], closed.loc[pct.idxmin()]
            print(line + "\n TRADES (closed)")
            print(f"  Closed trades        {len(closed):8d}   ({len(closed) / yrs:.0f} per year)")
            print(f"  Win rate             {len(win) / len(closed) * 100:8.1f}%")
            print(f"  Avg win / avg loss   {win.mean():+7.1f}% / {loss.mean():+.1f}%   "
                  f"(payoff {win.mean() / abs(loss.mean()):.2f})")
            print(f"  Expectancy / trade   {pct.mean():+8.2f}%")
            print(f"  Profit factor        {pf:8.2f}")
            print(f"  Avg weeks held       {closed['Weeks_Held'].mean():8.1f}   "
                  f"(winners {closed.loc[pct > 0, 'Weeks_Held'].mean():.1f}, "
                  f"losers {closed.loc[pct <= 0, 'Weeks_Held'].mean():.1f})")
            print(f"  Max losing streak    {max_streak:8d}")
            print(f"  Best trade           {best['P&L_%']:+8.1f}%   {best['Ticker']} ({best['Entry_Date']:%b %Y})")
            print(f"  Worst trade          {worst['P&L_%']:+8.1f}%   {worst['Ticker']} ({worst['Entry_Date']:%b %Y})")

        print(line + "\n EXPOSURE")
        print(f"  Avg positions held   {hist['Positions'].mean():8.1f} of {self.portfolio_size}")
        print(f"  Avg capital invested {hist['Invested_%'].mean():8.1f}%")

        # Calendar-year returns vs benchmark
        yearly = eq.resample("YE").last()
        starts = pd.concat([pd.Series([self.initial_capital]), yearly.iloc[:-1].reset_index(drop=True)])
        yr = pd.DataFrame({"Strategy %": (yearly.values / starts.values - 1) * 100}, index=pd.Index(yearly.index.year, name=None))
        if bench_eq is not None:
            by = bench_eq.resample("YE").last()
            bs = pd.concat([pd.Series([bench_eq.iloc[0]]), by.iloc[:-1].reset_index(drop=True)])
            yr[f"{self.benchmark[0]} %"] = pd.Series((by.values / bs.values - 1) * 100, index=by.index.year)
        yr.index.name = None
        print(line + "\n YEARLY RETURNS (first and last year are partial)")
        print(yr.round(1).to_string().replace("\n", "\n  ").join(["  ", ""]))

        if self.open_positions:
            op = pd.DataFrame(self.open_positions).sort_values("P&L_%", ascending=False)
            print(line + f"\n OPEN POSITIONS ({len(op)})   unrealised P&L {op['P&L'].sum():,.0f}")
            show = op[["Ticker", "Entry_Date", "Entry_Price", "Price", "P&L_%", "Weeks_Held"]].copy()
            show.columns = ["Ticker", "Entry", "Entry Px", "Last Px", "P&L %", "Weeks"]
            show["Entry"] = show["Entry"].dt.strftime("%Y-%m-%d")
            print(show.round(2).to_string(index=False).replace("\n", "\n  ").join(["  ", ""]))
        print("=" * 62)

    def export_results(self, prefix):
        pd.DataFrame(self.history).to_csv(f"{prefix}_portfolio.csv", index=False)
        closed = [t for t in self.trades if t["Type"] == "SELL"]
        pd.DataFrame(closed).drop(columns="Type", errors="ignore").to_csv(f"{prefix}_trades.csv", index=False)
        pd.DataFrame(self.open_positions).drop(columns=["Type", "Exit_Reason"], errors="ignore") \
            .rename(columns={"Date": "As_Of", "Price": "Last_Price", "Value": "Market_Value"}) \
            .to_csv(f"{prefix}_open_positions.csv", index=False)
        print(f"\nSaved to {Path(prefix).parent}/:")
        for suffix, what in [("portfolio", "weekly equity"), ("trades", "closed trades"),
                             ("open_positions", "positions still open")]:
            print(f"  {Path(prefix).name}_{suffix}.csv  ({what})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Weekly breakout backtest")
    ap.add_argument("--universe", default="nifty500", help="CSV in universes/ (nifty500, nasdaq, snp, ...)")
    ap.add_argument("--years", type=int, default=5)
    ap.add_argument("--capital", type=float, default=500000)
    ap.add_argument("--positions", type=int, default=20)
    ap.add_argument("--fill", choices=["next_open", "close"], default="next_open",
                    help="next_open = next week's Monday open (default); close = the signal week's Friday close")
    ap.add_argument("--cost", type=float, default=0.0, help="cost per side in %%, e.g. 0.1")
    ap.add_argument("--refresh", action="store_true", help="ignore the data cache and download everything again")
    ap.add_argument("--cache-hours", type=float, default=12, help="reuse cached data younger than this (default 12)")
    ap.add_argument("--max-buys", type=int, default=3, help="max new stocks bought per week (default 3)")
    ap.add_argument("--exit-ma", type=int, default=25, help="exit when the weekly close is below this N-week MA (default 25)")
    ap.add_argument("--min-cmo", type=float, default=None,
                    help="only buy if monthly CMO(10) is above this, e.g. 0 (default: no filter)")
    ap.add_argument("--regime", action="store_true", help="only buy while the index is above its 40-week MA")
    ap.add_argument("--trend", action="store_true", help="only buy stocks above a rising 40-week MA")
    ap.add_argument("--rank", choices=["weekly", "rs26"], default="weekly",
                    help="rank candidates by weekly %% gain (default) or 26-week return (rs26)")
    args = ap.parse_args()

    bt = WeeklyBreakoutBacktester(load_symbols(args.universe), years=args.years,
                                  initial_capital=args.capital, portfolio_size=args.positions,
                                  fill=args.fill, cost_pct=args.cost / 100,
                                  max_new_per_week=args.max_buys, exit_ma_weeks=args.exit_ma,
                                  min_monthly_cmo=args.min_cmo, regime=args.regime,
                                  trend=args.trend, rank=args.rank)
    bt.fetch_data(refresh=args.refresh, max_age_hours=args.cache_hours)
    bt.run_backtest()
    bt.print_results()
    RESULTS_DIR.mkdir(exist_ok=True)
    bt.export_results(str(RESULTS_DIR / f"breakout_backtest_{args.universe}_{args.fill}"))
