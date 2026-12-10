from pathlib import Path

import pandas as pd

from portfolio import Portfolio
from strategy import check_entry
from features import calculate_score


def run_backtest(data, cfg):
    """Daily loop. Signals are decided on a day's close and filled at the next bar's open,
    on that next day, so cash, holdings and equity always reflect trades that have happened."""

    portfolio = Portfolio(cfg["INITIAL_CAPITAL"], cfg)
    trades = []
    equity = []

    # Orders waiting for their fill day: symbol -> (fill_date, fill_bar_index, reason)
    pending_exits = {}
    pending_entries = []  # [(symbol, fill_date, fill_bar_index)], in rank order

    # Unified timeline
    all_dates = sorted(set().union(*[df.index for df in data.values()]))

    for date in all_dates:

        # ================= FILL EXITS (today's open) =================
        for symbol, (fill_date, j, exit_reason) in list(pending_exits.items()):
            if fill_date > date:
                continue

            df = data[symbol]
            fill_price = df.iloc[j]["Open"]
            pos = portfolio.positions[symbol]
            del pending_exits[symbol]

            # safety check: bad open -> keep the position, re-check tomorrow
            if fill_price is None or fill_price <= 0:
                continue

            portfolio.capital += pos["shares"] * fill_price
            print(f"exiting {symbol} - {exit_reason}")

            trades.append({
                "Symbol": symbol,
                "Entry Date": pos["entry_date"],
                "Exit Date": df.index[j],
                "Entry Price": pos["entry"],
                "shares": pos["shares"],
                "Exit Price": fill_price,
                "Return %": (fill_price - pos["entry"]) / pos["entry"] * 100,
                "reason": exit_reason
            })

            del portfolio.positions[symbol]

        # ================= FILL ENTRIES (today's open) =================
        still_pending = []
        for symbol, fill_date, j in pending_entries:
            if fill_date > date:
                still_pending.append((symbol, fill_date, j))
                continue

            df = data[symbol]
            entry_price = df.iloc[j]["Open"]

            # safety checks (cash is checked after this morning's exits have paid out)
            if entry_price is None or entry_price <= 0 or portfolio.capital <= 10000:
                continue

            portfolio.enter(symbol, entry_price, df.index[j], j)
        pending_entries = still_pending

        # ================= EXIT SIGNALS (today's close) =================
        for symbol in list(portfolio.positions.keys()):

            if symbol in pending_exits:
                continue

            df = data.get(symbol)
            if df is None or date not in df.index:
                continue

            i = df.index.get_loc(date)

            # cannot exit on last candle (no next open)
            if i + 1 >= len(df):
                continue

            row = df.iloc[i]

            portfolio.update(symbol, row)

            exit_flag, exit_reason = portfolio.check_exit(symbol, row, i, cfg, df)
            if exit_flag:
                pending_exits[symbol] = (df.index[i + 1], i + 1, exit_reason)

        # ================= ENTRY SIGNALS (today's close) =================
        candidates = []
        queued = {s for s, _, _ in pending_entries}

        for symbol, df in data.items():

            if symbol in portfolio.positions or symbol in queued:
                continue

            if date not in df.index:
                continue

            i = df.index.get_loc(date)

            # need a next candle to fill at (warm-up is checked in check_entry)
            if i + 1 >= len(df):
                continue

            try:
                reason = check_entry(df, i, cfg, symbol, debug=False)
                if reason == "":
                    score = calculate_score(df, i)

                    # skip bad scores
                    if score is None:
                        continue

                    candidates.append((symbol, score, i))

            except Exception as e:
                # skip bad data silently
                print(e)
                print(repr(e))
                continue

        # ================= RANK =================
        candidates.sort(key=lambda x: x[1], reverse=True)

        # ================= POSITION CONTROL =================
        slots_available = cfg["MAX_POSITIONS"] - len(portfolio.positions)
        if slots_available >= 0:
            for symbol, score, i in candidates[:cfg["TOP_N"]]:
                df = data[symbol]
                pending_entries.append((symbol, df.index[i + 1], i + 1))

        # ================= EQUITY (today's close) =================
        total_equity = portfolio.capital

        for s, pos in portfolio.positions.items():

            df = data.get(s)

            if df is None or date not in df.index:
                continue

            close_price = df.loc[date]["Close"]

            if close_price is None or close_price <= 0:
                continue

            total_equity += pos["shares"] * close_price

        equity.append({
            "Date": date,
            "Equity": total_equity,
            "Cash": portfolio.capital,
            "Positions": len(portfolio.positions)
        })

    # ================= OPEN POSITIONS AT THE END =================
    # Not sold: recorded at their last close so the stats include them.
    for symbol, pos in portfolio.positions.items():
        df = data[symbol]
        last_close = df["Close"].iloc[-1]
        trades.append({
            "Symbol": symbol,
            "Entry Date": pos["entry_date"],
            "Exit Date": df.index[-1],
            "Entry Price": pos["entry"],
            "shares": pos["shares"],
            "Exit Price": last_close,
            "Return %": (last_close - pos["entry"]) / pos["entry"] * 100,
            "reason": "OPEN (marked to market)"
        })

    export_portfolio_to_csv(portfolio.positions)
    return trades, equity

def export_portfolio_to_csv(data, filename=Path(__file__).resolve().parent / "results" / "current_positions.csv"):
    # 1. Convert nested dictionary to a DataFrame (orient='index' makes tickers the rows)
    df = pd.DataFrame.from_dict(data, orient="index")

    # 2. Move the ticker from the index into its own named column
    df.index.name = "ticker"
    df = df.reset_index()

    # Optional: Format the entry_date column cleanly so it doesn't show raw timestamp formatting
    if "entry_date" in df.columns:
        df["entry_date"] = pd.to_datetime(df["entry_date"]).dt.strftime(
            "%Y-%m-%d"
        )

    # 3. Export to CSV file
    df.to_csv(filename, index=False)
    print(f" Successfully exported portfolio to {filename}")
