import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from pathlib import Path

import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # repo root, for `common`
from common.universe import load_symbols
from common.indicators import cmo_series
from common.price_cache import load_daily

RESULTS_DIR = Path(__file__).resolve().parent / "results"


class CMOBacktester:
    def __init__(self, tickers, years, initial_capital=500000, portfolio_size=20,
                 weekly_ma_period=10):
        """
        Initialize the backtester

        Args:
            tickers: List of stock tickers to backtest
            years: Number of past years to backtest
            initial_capital: Starting capital (default: 500000)
            portfolio_size: Maximum number of positions (default: 20)
            weekly_ma_period: Weeks in the moving average used for the exit (default: 10)

        Execution model: signals are computed on a day's close and filled at the
        NEXT trading day's open. Each new position gets current equity / portfolio_size
        (capped at available cash), so position size compounds with the account.
        """
        self.tickers = tickers
        self.years = years
        self.initial_capital = initial_capital
        self.portfolio_size = portfolio_size
        self.weekly_ma_period = weekly_ma_period

        self.start_date = datetime.now() - timedelta(days=365 * years)
        self.end_date = datetime.now()

        self.portfolio = {}  # {ticker: {shares, entry_price, entry_date, cost}}
        self.cash = initial_capital
        self.portfolio_value_history = []
        self.trades = []          # closed round trips + BUY rows
        self.open_positions = []  # filled at the end: open positions marked to market
        self.pending_buys = []    # tickers to buy at next open
        self.pending_sells = {}   # {ticker: exit reason} to sell at next open
        self.data = {}

    def calculate_cmo(self, prices, period=10):
        """
        Calculate Chande Momentum Oscillator

        Args:
            prices: Series of prices
            period: CMO period (default: 10)

        Returns:
            Series of CMO values
        """
        print(f"    [CMO] Calculating CMO with period={period}")
        try:
            cmo = cmo_series(prices, period)
            print(f"    [CMO] CMO calculated successfully. NaN count: {cmo.isna().sum()}")
            return cmo
        except Exception as e:
            print(f"    [CMO ERROR] Failed to calculate CMO: {str(e)}")
            raise

    def calculate_ema(self, prices, period=50):
        """
        Calculate Exponential Moving Average

        Args:
            prices: Series of prices
            period: EMA period

        Returns:
            Series of EMA values
        """
        print(f"    [EMA] Calculating EMA with period={period}")
        try:
            ema = prices.ewm(span=period, adjust=False).mean()
            print(f"    [EMA] EMA calculated successfully. NaN count: {ema.isna().sum()}")
            return ema
        except Exception as e:
            print(f"    [EMA ERROR] Failed to calculate EMA: {str(e)}")
            raise

    def fetch_data(self, refresh=False, max_age_hours=12):
        """Load OHLCV data for all tickers from the local cache (data_cache/),
        downloading only tickers that are missing or older than max_age_hours."""
        print("[FETCH_DATA] Starting data fetch...")
        daily, cached, downloaded = load_daily(self.tickers, self.start_date, self.end_date,
                                               max_age_hours=max_age_hours, refresh=refresh)
        print(f"[FETCH_DATA] {cached} tickers from cache, {downloaded} downloaded")
        for ticker in self.tickers:
            try:
                print(f"[FETCH_DATA] Loading {ticker}...")
                df = daily[ticker].copy()

                print(f"[FETCH_DATA] Downloaded {ticker}: {len(df)} rows")
                print(f"[FETCH_DATA] Columns type: {type(df.columns)}")
                print(f"[FETCH_DATA] Raw columns: {df.columns.tolist()}")

                if len(df) == 0:
                    print(f"✗ {ticker}: No data found")
                    continue

                # Handle MultiIndex columns
                print(f"[FETCH_DATA] Processing columns for {ticker}...")
                if isinstance(df.columns, pd.MultiIndex):
                    print(f"[FETCH_DATA] MultiIndex detected, flattening...")
                    df.columns = ['_'.join(col).strip() if col[1] else col[0]
                                  for col in df.columns.values]
                    print(f"[FETCH_DATA] Flattened columns: {df.columns.tolist()}")

                # Convert column names to lowercase
                print(f"[FETCH_DATA] Converting column names to lowercase...")
                df.columns = [col.lower() for col in df.columns]
                print(f"[FETCH_DATA] Lowercase columns: {df.columns.tolist()}")

                # Reset index to make Date a column, then set it back as index
                print(f"[FETCH_DATA] Resetting index for {ticker}...")
                df = df.reset_index()
                print(f"[FETCH_DATA] After reset_index: {df.columns.tolist()}")

                # Find the date column (could be 'date', 'Date', or 'index')
                date_col = None
                for col in df.columns:
                    if col.lower() in ['date', 'index']:
                        date_col = col
                        break

                if date_col is None:
                    print(f"[FETCH_DATA ERROR] Could not find date column in {ticker}")
                    print(f"[FETCH_DATA] Available columns: {df.columns.tolist()}")
                    continue

                print(f"[FETCH_DATA] Found date column: {date_col}")
                df[date_col] = pd.to_datetime(df[date_col])
                df = df.set_index(date_col)
                print(f"[FETCH_DATA] Set {date_col} as index for {ticker}")

                # Remove duplicate indices
                print(f"[FETCH_DATA] Checking for duplicates in {ticker}...")
                duplicates = df.index.duplicated().sum()
                print(f"[FETCH_DATA] Found {duplicates} duplicate indices for {ticker}")
                df = df[~df.index.duplicated(keep='first')]

                print(f"[FETCH_DATA] Final columns for {ticker}: {df.columns.tolist()}")

                # Find the close column - look for column containing 'close'
                close_col = None
                for col in df.columns:
                    if 'close' in col.lower():
                        close_col = col
                        print(f"[FETCH_DATA] Found close column: {close_col}")
                        break

                if close_col is None:
                    print(f"[FETCH_DATA ERROR] Could not find close column in {ticker}")
                    print(f"[FETCH_DATA] Available columns: {df.columns.tolist()}")
                    continue

                print(f"[FETCH_DATA] Calculating indicators for {ticker}...")
                # Calculate Daily EMA
                df['daily_ema_50'] = self.calculate_ema(df[close_col], 50)

                # Calculate Weekly CMO
                print(f"[FETCH_DATA] Calculating weekly CMO for {ticker}...")
                weekly_prices = df[close_col].resample('W').last()
                print(f"[FETCH_DATA] Weekly prices for {ticker}: {len(weekly_prices)} rows")
                weekly_cmo = self.calculate_cmo(weekly_prices, 10)
                df['weekly_cmo_10'] = weekly_cmo.reindex(df.index, method='ffill')
                print(f"[FETCH_DATA] Weekly CMO for {ticker}: NaN count = {df['weekly_cmo_10'].isna().sum()}")

                # Calculate Monthly CMO
                print(f"[FETCH_DATA] Calculating monthly CMO for {ticker}...")
                monthly_prices = df[close_col].resample('ME').last()
                print(f"[FETCH_DATA] Monthly prices for {ticker}: {len(monthly_prices)} rows")
                monthly_cmo = self.calculate_cmo(monthly_prices, 10)
                df['monthly_cmo_10'] = monthly_cmo.reindex(df.index, method='ffill')
                print(f"[FETCH_DATA] Monthly CMO for {ticker}: NaN count = {df['monthly_cmo_10'].isna().sum()}")

                # Weekly close vs weekly moving average. Only known once the week is
                # complete, so the flag is set on the week's last actual trading day
                # (the fill then happens at the next day's open - no look-ahead).
                week_key = df.index.to_period('W')
                last_day_of_week = df.index.to_series().groupby(week_key).transform('max')
                weekly_close = df[close_col].groupby(week_key).last()
                weekly_ma = weekly_close.rolling(self.weekly_ma_period).mean()
                below = (weekly_close < weekly_ma)
                is_week_end = df.index == last_day_of_week.values
                df['weekly_ma'] = weekly_ma.reindex(week_key).values
                df['below_weekly_ma'] = below.reindex(week_key).values & is_week_end

                open_col = next((c for c in df.columns if c.startswith('open')), None)
                if open_col is None:
                    print(f"[FETCH_DATA ERROR] Could not find open column in {ticker}")
                    continue

                # Store only the columns we need with standardized names
                self.data[ticker] = pd.DataFrame({
                    'open': df[open_col],
                    'close': df[close_col],
                    'daily_ema_50': df['daily_ema_50'],
                    'weekly_cmo_10': df['weekly_cmo_10'],
                    'monthly_cmo_10': df['monthly_cmo_10'],
                    'weekly_ma': df['weekly_ma'],
                    'below_weekly_ma': df['below_weekly_ma'].astype(bool),
                })

                print(f"✓ {ticker}: {len(self.data[ticker])} rows loaded successfully")
                print(f"[FETCH_DATA] Data columns for {ticker}: {self.data[ticker].columns.tolist()}")
                print(f"[FETCH_DATA] Data sample for {ticker}:")
                print(self.data[ticker].head())

            except Exception as e:
                print(f"✗ {ticker}: Error - {str(e)}")
                import traceback
                traceback.print_exc()

    def get_current_price(self, ticker, date, field='close'):
        """Get the close (default) or open price at a specific date"""
        try:
            df = self.data.get(ticker)
            if df is None:
                print(f"[PRICE ERROR] No data found for {ticker}")
                return None

            if date not in df.index:
                print(f"[PRICE ERROR] Date {date} not found in {ticker}")
                return None

            price = df.loc[date, field]
            if not isinstance(price, pd.Series) and pd.isna(price):
                return None

            # If it's still a Series, get the first value
            if isinstance(price, pd.Series):
                if len(price) == 0:
                    print(f"[PRICE ERROR] Empty series for {ticker} on {date}")
                    return None
                price = price.iloc[0]

            price_float = float(price)
            print(f"[PRICE] {ticker} on {date}: ${price_float:.2f}")
            return price_float
        except Exception as e:
            print(f"[PRICE ERROR] Failed to get price for {ticker} on {date}: {str(e)}")
            return None

    def get_signal(self, ticker, date):
        """
        Get trading signal for a ticker at a specific date

        Returns:
            'BUY', 'SELL', or 'HOLD'
        """
        try:
            df = self.data.get(ticker)
            if df is None:
                print(f"[SIGNAL ERROR] No data for {ticker}")
                return 'HOLD'

            if date not in df.index:
                print(f"[SIGNAL ERROR] Date {date} not in index for {ticker}")
                return 'HOLD'

            # Get values
            row = df.loc[date]

            # If we get a DataFrame instead of Series, take first row
            if isinstance(row, pd.DataFrame):
                print(f"[SIGNAL] Got DataFrame for {ticker} on {date}, taking first row")
                row = row.iloc[0]

            monthly_cmo = row['monthly_cmo_10']
            weekly_cmo = row['weekly_cmo_10']
            daily_ema = row['daily_ema_50']
            close_price = row['close']

            print(
                f"[SIGNAL] {ticker} on {date}: monthly_cmo={monthly_cmo}, weekly_cmo={weekly_cmo}, daily_ema={daily_ema}, close={close_price}")

            # Convert to float if needed
            if isinstance(monthly_cmo, pd.Series):
                print(f"[SIGNAL] monthly_cmo is Series, taking first value")
                monthly_cmo = monthly_cmo.iloc[0]
            if isinstance(weekly_cmo, pd.Series):
                print(f"[SIGNAL] weekly_cmo is Series, taking first value")
                weekly_cmo = weekly_cmo.iloc[0]
            if isinstance(daily_ema, pd.Series):
                print(f"[SIGNAL] daily_ema is Series, taking first value")
                daily_ema = daily_ema.iloc[0]
            if isinstance(close_price, pd.Series):
                print(f"[SIGNAL] close_price is Series, taking first value")
                close_price = close_price.iloc[0]

            monthly_cmo = float(monthly_cmo)
            weekly_cmo = float(weekly_cmo)
            daily_ema = float(daily_ema)
            close_price = float(close_price)

            # Check for NaN values
            if pd.isna(monthly_cmo) or pd.isna(weekly_cmo) or pd.isna(daily_ema) or pd.isna(close_price):
                print(
                    f"[SIGNAL] NaN values for {ticker} on {date}: monthly_cmo={pd.isna(monthly_cmo)}, weekly_cmo={pd.isna(weekly_cmo)}, daily_ema={pd.isna(daily_ema)}, close={pd.isna(close_price)}")
                return 'HOLD'

            # Sell signal: Monthly CMO below -25 OR weekly close below the weekly MA
            if monthly_cmo < -25:
                print(f"[SIGNAL] SELL signal for {ticker}: monthly_cmo={monthly_cmo:.2f} < -25")
                self.last_exit_reason = 'Monthly CMO < -25'
                return 'SELL'
            if bool(row['below_weekly_ma']):
                print(f"[SIGNAL] SELL signal for {ticker}: weekly close {close_price:.2f} "
                      f"< {self.weekly_ma_period}-week MA {float(row['weekly_ma']):.2f}")
                self.last_exit_reason = f'Weekly close < {self.weekly_ma_period}W MA'
                return 'SELL'

            # Buy signal: Monthly CMO above 25 AND close above 50-day EMA
            if (monthly_cmo > 25 and close_price > daily_ema):
                print(
                    f"[SIGNAL] BUY signal for {ticker}: monthly_cmo={monthly_cmo:.2f} > 25 AND close={close_price:.2f} > ema={daily_ema:.2f}")
                return 'BUY'

            return 'HOLD'

        except Exception as e:
            print(f"[SIGNAL ERROR] Exception for {ticker} on {date}: {str(e)}")
            import traceback
            traceback.print_exc()
            return 'HOLD'

    def get_eligible_tickers(self, date):
        """Get list of tickers with valid data at a specific date"""
        eligible = []
        for ticker in self.tickers:
            if ticker in self.data and date in self.data[ticker].index:
                eligible.append(ticker)
        return eligible

    def run_backtest(self):
        """Run the backtest"""
        if not self.data:
            print("[BACKTEST ERROR] No data loaded. Please run fetch_data() first.")
            return

        print("[BACKTEST] Starting backtest...")
        print(f"[BACKTEST] Data available for tickers: {list(self.data.keys())}")

        # Get all trading dates
        all_dates = set()
        for ticker in self.data:
            all_dates.update(self.data[ticker].index)

        all_dates = sorted(list(all_dates))
        total_dates = len(all_dates)
        print(f"[BACKTEST] Total trading dates: {total_dates}")
        print(f"[BACKTEST] Date range: {all_dates[0].strftime('%Y-%m-%d')} to {all_dates[-1].strftime('%Y-%m-%d')}")

        for i, date in enumerate(all_dates):
            if i % max(1, total_dates // 10) == 0:
                print(f"[BACKTEST] Processing date {i}/{total_dates}: {date.strftime('%Y-%m-%d')}")

            eligible_tickers = self.get_eligible_tickers(date)

            # 1) Fill yesterday's orders at today's open: sells first, then buys.
            for ticker, reason in list(self.pending_sells.items()):
                if self.sell(ticker, date, reason):
                    del self.pending_sells[ticker]  # no open price today -> retry tomorrow
            buys, self.pending_buys = self.pending_buys, []
            for ticker in buys:
                if len(self.portfolio) >= self.portfolio_size:
                    break
                print(f"[BACKTEST] Executing BUY for {ticker}")
                self.buy(ticker, date)

            # 2) Signals on today's close -> orders for tomorrow's open.
            for ticker in list(self.portfolio.keys()):
                if ticker not in eligible_tickers or ticker in self.pending_sells:
                    continue
                if self.get_signal(ticker, date) == 'SELL':
                    self.pending_sells[ticker] = self.last_exit_reason

            buy_candidates = []
            for ticker in eligible_tickers:
                if ticker in self.portfolio:
                    continue  # Already holding
                if self.get_signal(ticker, date) == 'BUY':
                    buy_candidates.append(ticker)

            # Slots free tomorrow = max positions - positions that stay open
            slots_available = self.portfolio_size - (len(self.portfolio) - len(self.pending_sells))
            if len(buy_candidates) > 0:
                print(f"[BACKTEST] Available slots: {slots_available}, Buy candidates: {len(buy_candidates)}")
            self.pending_buys = buy_candidates[:max(0, slots_available)]

            # Record portfolio value
            portfolio_value = self.get_portfolio_value(date)
            self.portfolio_value_history.append({
                'Date': date,
                'Portfolio_Value': portfolio_value,
                'Cash': self.cash,
                'Positions': len(self.portfolio)
            })

        self.mark_open_positions(all_dates[-1])
        print("[BACKTEST] ✓ Backtest completed")

    def position_value(self, ticker, date, field='close'):
        """Value of a held position; falls back to the last known close if no price today."""
        pos = self.portfolio[ticker]
        price = self.get_current_price(ticker, date, field)
        if price is None:
            price = self.get_current_price(ticker, date)  # e.g. open missing, close present
        if price is not None:
            pos['last_price'] = price
        return pos['shares'] * pos['last_price']

    def equity(self, date, field='close'):
        return self.cash + sum(self.position_value(t, date, field) for t in self.portfolio)

    def buy(self, ticker, date):
        """Buy a stock at the open. Size = current equity / portfolio_size, capped at cash."""
        print(f"[BUY] Attempting to buy {ticker} on {date}")
        price = self.get_current_price(ticker, date, 'open')
        if price is None:
            print(f"[BUY ERROR] Failed to get open price for {ticker}")
            return

        target = self.equity(date, 'open') / self.portfolio_size
        cost = min(target, self.cash)
        if cost < 0.5 * target:  # not enough cash left for a meaningful position
            print(f"[BUY ERROR] Insufficient cash: ${self.cash:,.2f} < half of ${target:,.2f}")
            return

        shares = cost / price
        self.portfolio[ticker] = {
            'shares': shares,
            'entry_price': price,
            'entry_date': date,
            'cost': cost,
            'last_price': price,
        }
        self.cash -= cost

        print(f"[BUY] ✓ Bought {shares:.2f} shares of {ticker} at ${price:.2f}")

        self.trades.append({
            'Date': date,
            'Type': 'BUY',
            'Ticker': ticker,
            'Price': price,
            'Shares': shares,
            'Value': cost
        })

    def _close_record(self, ticker, date, price, rtype, reason):
        position = self.portfolio[ticker]
        value = position['shares'] * price
        pnl = value - position['cost']
        return {
            'Date': date,
            'Type': rtype,
            'Ticker': ticker,
            'Price': price,
            'Shares': position['shares'],
            'Value': value,
            'Entry_Date': position['entry_date'],
            'Entry_Price': position['entry_price'],
            'P&L': pnl,
            'P&L_%': pnl / position['cost'] * 100,
            'Days_Held': (date - position['entry_date']).days,
            'Exit_Reason': reason,
        }

    def sell(self, ticker, date, reason=''):
        """Sell a stock at the open. Returns True if filled."""
        print(f"[SELL] Attempting to sell {ticker} on {date}")
        if ticker not in self.portfolio:
            print(f"[SELL ERROR] {ticker} not in portfolio")
            return True  # nothing to retry

        price = self.get_current_price(ticker, date, 'open')
        if price is None:
            print(f"[SELL ERROR] No open price for {ticker} on {date}, retrying next day")
            return False

        rec = self._close_record(ticker, date, price, 'SELL', reason)
        self.cash += rec['Value']
        print(f"[SELL] ✓ Sold {rec['Shares']:.2f} shares of {ticker} at ${price:.2f}, "
              f"P&L: ${rec['P&L']:,.2f} ({rec['P&L_%']:.2f}%) [{reason}]")
        self.trades.append(rec)
        del self.portfolio[ticker]
        return True

    def mark_open_positions(self, date):
        """Record still-open positions at the last close (not sold, cash unchanged)."""
        self.open_positions = []
        for ticker in self.portfolio:
            price = self.position_value(ticker, date) / self.portfolio[ticker]['shares']
            self.open_positions.append(
                self._close_record(ticker, date, price, 'OPEN', 'Open (marked to market)'))

    def get_portfolio_value(self, date):
        """Cash + positions at today's close (last known close if a price is missing)."""
        return self.equity(date)

    def print_results(self):
        """Print backtest results"""
        print("\n[RESULTS] Generating results...")
        if not self.portfolio_value_history:
            print("[RESULTS ERROR] No results to display")
            return

        results_df = pd.DataFrame(self.portfolio_value_history)

        initial_value = self.initial_capital
        final_value = results_df['Portfolio_Value'].iloc[-1]
        total_return = final_value - initial_value
        total_return_pct = (total_return / initial_value) * 100

        # Calculate annualized return
        days_traded = (results_df['Date'].iloc[-1] - results_df['Date'].iloc[0]).days
        years_traded = days_traded / 365.0
        if years_traded > 0:
            annualized_return = (((final_value / initial_value) ** (1 / years_traded)) - 1) * 100
        else:
            annualized_return = 0

        # Calculate Sharpe Ratio (assuming 0% risk-free rate)
        daily_returns = results_df['Portfolio_Value'].pct_change().dropna()
        if len(daily_returns) > 0 and daily_returns.std() > 0:
            sharpe_ratio = daily_returns.mean() / daily_returns.std() * np.sqrt(252)
        else:
            sharpe_ratio = 0

        # Calculate max drawdown
        if len(daily_returns) > 0:
            cum_returns = (1 + daily_returns).cumprod()
            running_max = cum_returns.expanding().max()
            drawdown = (cum_returns - running_max) / running_max
            max_drawdown = drawdown.min() * 100
        else:
            max_drawdown = 0

        print("\n" + "=" * 60)
        print("BACKTEST RESULTS")
        print("=" * 60)
        print(f"Initial Capital:        ${initial_value:,.2f}")
        print(f"Final Portfolio Value:  ${final_value:,.2f}")
        print(f"Total Return:           ${total_return:,.2f} ({total_return_pct:.2f}%)")
        print(f"Annualized Return:      {annualized_return:.2f}%")
        print(f"Sharpe Ratio:           {sharpe_ratio:.2f}")
        print(f"Max Drawdown:           {max_drawdown:.2f}%")
        closed = [t for t in self.trades if t['Type'] == 'SELL']
        opened = self.open_positions
        n_buys = len([t for t in self.trades if t['Type'] == 'BUY'])
        print(f"Positions Opened:       {n_buys}")
        print(f"Closed Trades:          {len(closed)}")
        print(f"Still Open at End:      {len(opened)} (marked to market at last close)")

        def summarize(label, rows):
            if not rows:
                return
            pnl = np.array([t['P&L'] for t in rows])
            pct = np.array([t['P&L_%'] for t in rows])
            wins, losses = pnl[pnl > 0], pnl[pnl < 0]
            pf = wins.sum() / -losses.sum() if len(losses) else float('inf')
            print(f"\n{label} ({len(rows)})")
            print(f"  Win Rate:             {len(wins) / len(rows) * 100:.1f}% ({len(wins)} W / {len(losses)} L)")
            print(f"  Average P&L:          ${pnl.mean():,.2f} ({pct.mean():.2f}%)")
            print(f"  Avg Win / Avg Loss:   {wins.mean() if len(wins) else 0:,.2f} / "
                  f"{losses.mean() if len(losses) else 0:,.2f}")
            print(f"  Profit Factor:        {pf:.2f}")
            print(f"  Avg Days Held:        {np.mean([t['Days_Held'] for t in rows]):.0f}")

        summarize("Closed trades", closed)
        summarize("Closed + open (open marked to market)", closed + opened)

        if closed:
            print("\nExits by reason:")
            print(pd.Series([t['Exit_Reason'] for t in closed]).value_counts().to_string())

        print("=" * 60)

        # Print last 10 trades
        if self.trades:
            print("\nLast 10 Trades:")
            trades_df = pd.DataFrame(self.trades[-10:])
            print(trades_df.to_string(index=False))

        # Print portfolio value over time
        print("\n\nPortfolio Value Over Time (Sample):")
        sample_df = results_df[['Date', 'Portfolio_Value', 'Positions']].iloc[::max(1, len(results_df) // 10)]
        print(sample_df.to_string(index=False))

    def export_results(self, filename_prefix='backtest'):
        """Export results to CSV files"""
        print(f"\n[EXPORT] Exporting results...")
        if self.portfolio_value_history:
            pd.DataFrame(self.portfolio_value_history).to_csv(f'{filename_prefix}_portfolio.csv', index=False)
            print(f"✓ Portfolio history exported to {filename_prefix}_portfolio.csv")

        if self.trades or self.open_positions:
            pd.DataFrame(self.trades + self.open_positions).to_csv(f'{filename_prefix}_trades.csv', index=False)
            print(f"✓ Trades exported to {filename_prefix}_trades.csv")


# Example usage
if __name__ == "__main__":
    # List of tickers to backtest (only 2 tickers)
    tickers = load_symbols("nasdaq")


    # Number of years to backtest
    years = 5

    # Initial capital
    initial_capital = 500000

    print(f"[MAIN] Starting backtest with tickers: {tickers}, years: {years}")

    # Create backtester
    backtester = CMOBacktester(tickers, years, initial_capital)

    # Run backtest
    print(f"[MAIN] Fetching data...")
    backtester.fetch_data()

    print(f"[MAIN] Running backtest...")
    backtester.run_backtest()

    print(f"[MAIN] Printing results...")
    backtester.print_results()

    print(f"[MAIN] Exporting results...")
    RESULTS_DIR.mkdir(exist_ok=True)
    backtester.export_results(str(RESULTS_DIR / 'stock_backtest'))

    print(f"[MAIN] ✓ Backtest complete!")