# metrics.py
"""Backtest statistics for the Minervini engine.

compute_metrics() returns a dict of headline numbers (as before, plus CAGR,
benchmark comparison, risk ratios, trade quality and exposure), prints a
scorecard with yearly returns vs the benchmark, saves trades/equity CSVs, and
appends one row per run to results/strategy_runs.csv so different configs and
strategies can be compared side by side.
"""
from datetime import datetime
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from config import CONFIG

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root, for `common`
from common.price_cache import load_daily

RESULTS_DIR = Path(__file__).resolve().parent / "results"
TRADING_DAYS = 252
BENCHMARKS = {"INDIA": ("^NSEI", "Nifty 50"), "US": ("^GSPC", "S&P 500")}

# Config keys shown in the scorecard and saved in the run log
CONFIG_KEYS = ["MARKET", "MAX_POSITIONS", "TOP_N", "BREAKOUT_VOLUME_MULT", "BREAKOUT_STRENGTH",
               "MIN_ADX", "MAX_EXTENSION", "MIN_NEAR_HIGH", "RS_LOOKBACK", "MIN_LIQUIDITY",
               "PARTIAL_PROFIT", "PARTIAL_SELL", "TRAIL_INITIAL", "TRAIL_AFTER_PARTIAL"]


# ---------------------------------------------------------------- helpers
def _cagr(series, start_value=None):
    start_value = series.iloc[0] if start_value is None else start_value
    years = (series.index[-1] - series.index[0]).days / 365.25
    return ((series.iloc[-1] / start_value) ** (1 / years) - 1) * 100 if years > 0 else 0.0


def _drawdown(series):
    """(max DD %, peak date, trough date, recovery date or None)."""
    dd = series / series.cummax() - 1
    trough = dd.idxmin()
    peak = series.loc[:trough].idxmax()
    after = series.loc[trough:]
    rec = after[after >= series.loc[peak]]
    return dd.min() * 100, peak, trough, (rec.index[0] if len(rec) else None)


def _yearly(series, start_value):
    year_end = series.resample("YE").last()
    starts = np.r_[start_value, year_end.values[:-1]]
    return pd.Series((year_end.values / starts - 1) * 100, index=year_end.index.year)


def load_benchmark(market, start, end):
    """Daily close of the market's index between start and end (None if unavailable)."""
    symbol, name = BENCHMARKS.get(market, BENCHMARKS["US"])
    try:
        daily, _, _ = load_daily([symbol], pd.Timestamp(start) - pd.Timedelta(days=7),
                                 pd.Timestamp(end) + pd.Timedelta(days=1))
        close = daily[symbol]["Close"]
        close = close[(close.index >= pd.Timestamp(start)) & (close.index <= pd.Timestamp(end))]
        return (name, close) if len(close) > 1 else None
    except Exception as e:
        print(f"Benchmark {symbol} unavailable: {e}")
        return None


# ---------------------------------------------------------------- main
def compute_metrics(trades, equity, initial, cfg=None, benchmark=True, verbose=True, label=""):
    """Headline stats dict. benchmark=True loads Nifty 50 / S&P 500 for cfg['MARKET']."""
    if len(trades) == 0 or len(equity) == 0:
        return {}
    cfg = cfg or CONFIG

    trades = pd.DataFrame(trades)
    equity = pd.DataFrame(equity)
    equity["Date"] = pd.to_datetime(equity["Date"])
    eq = equity.set_index("Date")["Equity"]
    eq = eq[~eq.index.duplicated(keep="last")]

    # ===== RETURNS =====
    final_equity = eq.iloc[-1]
    total_return = (final_equity - initial) / initial * 100
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = _cagr(eq, initial)

    # ===== RISK =====
    rets = eq.pct_change().dropna()
    vol = rets.std() * np.sqrt(TRADING_DAYS) * 100
    sharpe = rets.mean() / rets.std() * np.sqrt(TRADING_DAYS) if rets.std() > 0 else 0
    downside = rets[rets < 0].std()
    sortino = rets.mean() / downside * np.sqrt(TRADING_DAYS) if downside > 0 else 0
    max_dd, dd_peak, dd_trough, dd_recovered = _drawdown(eq)
    calmar = cagr / abs(max_dd) if max_dd else 0
    equity["Peak"] = equity["Equity"].cummax()
    equity["DD"] = (equity["Equity"] - equity["Peak"]) / equity["Peak"]

    # ===== BENCHMARK =====
    bench = load_benchmark(cfg.get("MARKET", "US"), eq.index[0], eq.index[-1]) if benchmark else None
    b_stats = {}
    if bench is not None:
        b_name, b_close = bench
        b_rets = b_close.pct_change().dropna()
        joined = pd.concat([rets, b_rets], axis=1, join="inner").dropna()
        beta = joined.cov().iloc[0, 1] / joined.iloc[:, 1].var() if len(joined) > 20 else np.nan
        corr = joined.corr().iloc[0, 1] if len(joined) > 20 else np.nan
        b_cagr = _cagr(b_close)
        b_stats = {
            "name": b_name, "cagr": b_cagr,
            "total": (b_close.iloc[-1] / b_close.iloc[0] - 1) * 100,
            "max_dd": _drawdown(b_close)[0],
            "beta": beta, "corr": corr,
            "yearly": _yearly(b_close, b_close.iloc[0]),
        }

    # ===== TRADES =====
    is_open = trades["reason"].astype(str).str.startswith("OPEN")
    closed = trades[~is_open].copy()
    for df in (trades, closed):
        df["P&L"] = df["shares"] * (df["Exit Price"] - df["Entry Price"])
        df["Days"] = (pd.to_datetime(df["Exit Date"]) - pd.to_datetime(df["Entry Date"])).dt.days

    def trade_stats(t):
        if t.empty:
            return {}
        wins, losses = t[t["Return %"] > 0], t[t["Return %"] <= 0]
        win_rate = len(wins) / len(t) * 100
        avg_win = wins["Return %"].mean() if len(wins) else 0
        avg_loss = losses["Return %"].mean() if len(losses) else 0
        gross_loss = -t.loc[t["P&L"] < 0, "P&L"].sum()
        streak = longest = 0
        for r in t.sort_values("Exit Date")["Return %"]:
            streak = streak + 1 if r <= 0 else 0
            longest = max(longest, streak)
        return {
            "n": len(t), "win_rate": win_rate, "avg_win": avg_win, "avg_loss": avg_loss,
            "payoff": avg_win / abs(avg_loss) if avg_loss else np.nan,
            "expectancy": (win_rate / 100 * avg_win) + ((1 - win_rate / 100) * avg_loss),
            "profit_factor": t.loc[t["P&L"] > 0, "P&L"].sum() / gross_loss if gross_loss else np.nan,
            "days": t["Days"].mean(),
            "days_win": wins["Days"].mean() if len(wins) else np.nan,
            "days_loss": losses["Days"].mean() if len(losses) else np.nan,
            "streak": longest,
            "best": t.loc[t["Return %"].idxmax()], "worst": t.loc[t["Return %"].idxmin()],
            "top10_share": (t["P&L"].nlargest(max(1, len(t) // 10)).sum() / t["P&L"].sum() * 100
                            if t["P&L"].sum() > 0 else np.nan),
        }

    ts_all = trade_stats(trades)
    ts_closed = trade_stats(closed)

    # ===== EXPOSURE =====
    invested = (1 - equity["Cash"] / equity["Equity"]).mean() * 100 if "Cash" in equity else np.nan
    avg_positions = equity["Positions"].mean() if "Positions" in equity else np.nan

    # ===== SAVE CSVs =====
    RESULTS_DIR.mkdir(exist_ok=True)
    suffix = "ind" if cfg.get("MARKET") == "INDIA" else "us"
    trades.to_csv(RESULTS_DIR / f"trades_{suffix}.csv", index=False)
    equity.to_csv(RESULTS_DIR / f"equity_{suffix}.csv", index=False)
    yearly = pd.DataFrame({"Strategy %": _yearly(eq, initial)})
    if b_stats:
        yearly[f"{b_stats['name']} %"] = b_stats["yearly"]
        yearly["Excess %"] = yearly["Strategy %"] - yearly[f"{b_stats['name']} %"]
    yearly.index.name = "Year"
    yearly.round(2).to_csv(RESULTS_DIR / f"yearly_{suffix}.csv")

    stats = {
        # keys kept from the original output (run.py and old notes use them)
        "Return %": round(total_return),
        "Win Rate": round(ts_all["win_rate"]),
        "Expectancy": round(ts_all["expectancy"]),
        "avg win": round(ts_all["avg_win"]),
        "avg loss": round(ts_all["avg_loss"]),
        "Max DD": round(max_dd),
        "Trades": len(trades),  # includes positions still open, marked at last close
        "Open": int(is_open.sum()),
        # new
        "CAGR %": round(cagr, 1),
        "Benchmark CAGR %": round(b_stats["cagr"], 1) if b_stats else None,
        "Excess CAGR %": round(cagr - b_stats["cagr"], 1) if b_stats else None,
        "Sharpe": round(sharpe, 2),
        "Sortino": round(sortino, 2),
        "Calmar": round(calmar, 2),
        "Volatility %": round(vol, 1),
        "Beta": round(b_stats["beta"], 2) if b_stats else None,
        "Profit Factor": round(ts_closed.get("profit_factor", np.nan), 2),
        "Payoff": round(ts_closed.get("payoff", np.nan), 2),
        "Invested %": round(invested),
    }

    stats = {k: (float(v) if isinstance(v, np.floating) else v) for k, v in stats.items()}
    _append_run_log(stats, cfg, eq, label)
    if verbose:
        _print_scorecard(stats, cfg, eq, initial, years, max_dd, dd_peak, dd_trough, dd_recovered,
                         vol, sharpe, sortino, calmar, rets, b_stats, ts_closed, ts_all,
                         closed, trades, is_open, avg_positions, invested, yearly)
    return stats


def _append_run_log(stats, cfg, eq, label):
    """One row per run in results/strategy_runs.csv (config + key metrics)."""
    row = {"Run At": datetime.now().strftime("%Y-%m-%d %H:%M"), "Label": label,
           "Period": f"{eq.index[0]:%Y-%m-%d} -> {eq.index[-1]:%Y-%m-%d}"}
    row.update({k: cfg.get(k) for k in CONFIG_KEYS})
    row.update(stats)
    path = RESULTS_DIR / "strategy_runs.csv"
    new = pd.DataFrame([row])
    if path.exists():
        new = pd.concat([pd.read_csv(path), new], ignore_index=True)
    new.to_csv(path, index=False)


def _print_scorecard(stats, cfg, eq, initial, years, max_dd, dd_peak, dd_trough, dd_recovered,
                     vol, sharpe, sortino, calmar, rets, b, tc, ta, closed, trades, is_open,
                     avg_positions, invested, yearly):
    line = "-" * 64
    f2 = lambda v, fmt="{:.2f}": "n/a" if v is None or pd.isna(v) else fmt.format(v)
    print("\n" + "=" * 64)
    print(f" MINERVINI BACKTEST SCORECARD  ({cfg.get('MARKET')})")
    print("=" * 64)
    print(" Config  " + ", ".join(f"{k}={cfg.get(k)}" for k in CONFIG_KEYS if k != "MARKET"))
    print(f" Period  {eq.index[0]:%d %b %Y} -> {eq.index[-1]:%d %b %Y} ({years:.1f} yrs)")
    print(f" Capital {initial:,.0f} -> {eq.iloc[-1]:,.0f}")

    print(line + "\n RETURNS")
    print(f"  Total return           {stats['Return %']:>8}%")
    print(f"  CAGR                   {stats['CAGR %']:>8.1f}%")
    if b:
        print(f"  {b['name']} CAGR".ljust(25) + f"{b['cagr']:>8.1f}%   (total {b['total']:.1f}%, max DD {b['max_dd']:.1f}%)")
        print(f"  Excess CAGR".ljust(25) + f"{stats['CAGR %'] - b['cagr']:>8.1f}% per year")
        print(f"  Beta / correlation     {f2(b['beta']):>8} / {f2(b['corr'])}")

    print(line + "\n RISK")
    rec = f"recovered {dd_recovered:%b %Y}" if dd_recovered is not None else "not yet recovered"
    print(f"  Max drawdown           {max_dd:>8.1f}%   ({dd_peak:%b %Y} -> {dd_trough:%b %Y}, {rec})")
    print(f"  Volatility (annual)    {vol:>8.1f}%")
    print(f"  Sharpe                 {sharpe:>8.2f}")
    print(f"  Sortino                {sortino:>8.2f}")
    print(f"  Calmar (CAGR / DD)     {calmar:>8.2f}")
    print(f"  Worst day              {rets.min() * 100:>8.1f}%")

    if tc:
        print(line + f"\n TRADES  (closed)")
        print(f"  Closed trades          {tc['n']:>8}   ({tc['n'] / years:.0f} per year)")
        print(f"  Win rate               {tc['win_rate']:>8.1f}%")
        print(f"  Avg win / avg loss     {tc['avg_win']:>+7.1f}% / {tc['avg_loss']:+.1f}%   (payoff {f2(tc['payoff'])})")
        print(f"  Expectancy / trade     {tc['expectancy']:>+8.2f}%")
        print(f"  Profit factor          {f2(tc['profit_factor']):>8}")
        print(f"  Avg days held          {tc['days']:>8.0f}   (winners {f2(tc['days_win'], '{:.0f}')}, "
              f"losers {f2(tc['days_loss'], '{:.0f}')})")
        print(f"  Max losing streak      {tc['streak']:>8}")
        print(f"  Top 10% trades' share  {f2(tc['top10_share'], '{:.0f}'):>8}% of profit")
        print(f"  Best trade             {tc['best']['Return %']:>+8.1f}%   {tc['best']['Symbol']}")
        print(f"  Worst trade            {tc['worst']['Return %']:>+8.1f}%   {tc['worst']['Symbol']}")
        print("  Exits by reason:")
        for reason, n in closed["reason"].value_counts().items():
            print(f"    {n:>5}  {reason}")
    if ta and is_open.any():
        print(f"  Incl. {int(is_open.sum())} open: win rate {ta['win_rate']:.1f}%, expectancy {ta['expectancy']:+.2f}%")

    print(line + "\n EXPOSURE")
    print(f"  Avg positions held     {avg_positions:>8.1f} of {cfg.get('MAX_POSITIONS')}")
    print(f"  Avg capital invested   {invested:>8.1f}%")

    print(line + "\n YEARLY RETURNS (first and last year are partial)")
    print("  " + yearly.rename_axis(None).round(1).to_string().replace("\n", "\n  "))

    if is_open.any():
        op = trades[is_open].sort_values("Return %", ascending=False)
        print(line + f"\n OPEN POSITIONS ({len(op)})   unrealised P&L {op['P&L'].sum():,.0f}")
        show = op[["Symbol", "Entry Date", "Entry Price", "Exit Price", "Return %"]].copy()
        show.columns = ["Symbol", "Entry", "Entry Px", "Last Px", "P&L %"]
        show["Entry"] = pd.to_datetime(show["Entry"]).dt.strftime("%Y-%m-%d")
        print("  " + show.round(2).to_string(index=False).replace("\n", "\n  "))
    print("=" * 64)
    print(f" Saved: results/trades_*.csv, equity_*.csv, yearly_*.csv; run appended to results/strategy_runs.csv")
