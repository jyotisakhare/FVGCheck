import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from pathlib import Path

import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # repo root, for `common`
from common.universe import load_symbols
from common.indicators import cmo_series

RESULTS_DIR = Path(__file__).resolve().parent / "results"


class CMOBacktester:
    def __init__(self, tickers, years, initial_capital=500000, portfolio_size=20):
        """
        Initialize the backtester

        Args:
            tickers: List of stock tickers to backtest
            years: Number of past years to backtest
            initial_capital: Starting capital (default: 500000)
            portfolio_size: Maximum number of positions (default: 20)
        """
        self.tickers = tickers
        self.years = years
        self.initial_capital = initial_capital
        self.portfolio_size = portfolio_size
        self.capital_per_position = initial_capital / portfolio_size

        self.start_date = datetime.now() - timedelta(days=365 * years)
        self.end_date = datetime.now()

        self.portfolio = {}  # {ticker: {shares, entry_price, entry_date}}
        self.cash = initial_capital
        self.portfolio_value_history = []
        self.trades = []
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

    def fetch_data(self):
        """Fetch OHLCV data for all tickers"""
        print("[FETCH_DATA] Starting data fetch...")
        for ticker in self.tickers:
            try:
                print(f"[FETCH_DATA] Fetching {ticker}...")
                df = yf.download(ticker, start=self.start_date, end=self.end_date,
                                 progress=False, threads=False)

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

                # Store only the columns we need with standardized names
                self.data[ticker] = pd.DataFrame({
                    'close': df[close_col],
                    'daily_ema_50': df['daily_ema_50'],
                    'weekly_cmo_10': df['weekly_cmo_10'],
                    'monthly_cmo_10': df['monthly_cmo_10']
                })

                print(f"✓ {ticker}: {len(self.data[ticker])} rows loaded successfully")
                print(f"[FETCH_DATA] Data columns for {ticker}: {self.data[ticker].columns.tolist()}")
                print(f"[FETCH_DATA] Data sample for {ticker}:")
                print(self.data[ticker].head())

            except Exception as e:
                print(f"✗ {ticker}: Error - {str(e)}")
                import traceback
                traceback.print_exc()

    def get_current_price(self, ticker, date):
        """Get price at a specific date"""
        try:
            df = self.data.get(ticker)
            if df is None:
                print(f"[PRICE ERROR] No data found for {ticker}")
                return None

            if date not in df.index:
                print(f"[PRICE ERROR] Date {date} not found in {ticker}")
                return None

            price = df.loc[date, 'close']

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

            # Sell signal: Weekly CMO below -25
            if monthly_cmo < -25:
                print(f"[SIGNAL] SELL signal for {ticker}: weekly_cmo={weekly_cmo:.2f} < -25")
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

            # Check for sell signals
            tickers_to_sell = []
            for ticker in list(self.portfolio.keys()):
                if ticker not in eligible_tickers:
                    continue

                signal = self.get_signal(ticker, date)
                if signal == 'SELL':
                    tickers_to_sell.append(ticker)

            # Execute sells
            for ticker in tickers_to_sell:
                print(f"[BACKTEST] Executing SELL for {ticker}")
                self.sell(ticker, date)

            # Check for buy signals
            buy_candidates = []
            for ticker in eligible_tickers:
                if ticker in self.portfolio:
                    continue  # Already holding

                signal = self.get_signal(ticker, date)
                if signal == 'BUY':
                    buy_candidates.append(ticker)

            # Execute buys (up to portfolio_size positions)
            slots_available = self.portfolio_size - len(self.portfolio)
            if len(buy_candidates) > 0:
                print(f"[BACKTEST] Available slots: {slots_available}, Buy candidates: {len(buy_candidates)}")
            for ticker in buy_candidates[:slots_available]:
                print(f"[BACKTEST] Executing BUY for {ticker}")
                self.buy(ticker, date)

            # Record portfolio value
            portfolio_value = self.get_portfolio_value(date)
            self.portfolio_value_history.append({
                'Date': date,
                'Portfolio_Value': portfolio_value,
                'Cash': self.cash,
                'Positions': len(self.portfolio)
            })

        print("[BACKTEST] ✓ Backtest completed")

    def buy(self, ticker, date):
        """Buy a stock"""
        print(f"[BUY] Attempting to buy {ticker} on {date}")
        price = self.get_current_price(ticker, date)
        if price is None:
            print(f"[BUY ERROR] Failed to get price for {ticker}")
            return

        if self.cash < self.capital_per_position:
            print(f"[BUY ERROR] Insufficient cash: ${self.cash:,.2f} < ${self.capital_per_position:,.2f}")
            return

        shares = self.capital_per_position / price
        self.portfolio[ticker] = {
            'shares': shares,
            'entry_price': price,
            'entry_date': date
        }
        self.cash -= self.capital_per_position

        print(f"[BUY] ✓ Bought {shares:.2f} shares of {ticker} at ${price:.2f}")

        self.trades.append({
            'Date': date,
            'Type': 'BUY',
            'Ticker': ticker,
            'Price': price,
            'Shares': shares,
            'Value': self.capital_per_position
        })

    def sell(self, ticker, date):
        """Sell a stock"""
        print(f"[SELL] Attempting to sell {ticker} on {date}")
        if ticker not in self.portfolio:
            print(f"[SELL ERROR] {ticker} not in portfolio")
            return

        price = self.get_current_price(ticker, date)
        if price is None:
            print(f"[SELL ERROR] Failed to get price for {ticker}")
            return

        position = self.portfolio[ticker]
        sale_value = position['shares'] * price
        pnl = sale_value - self.capital_per_position
        pnl_pct = (pnl / self.capital_per_position) * 100

        self.cash += sale_value

        print(
            f"[SELL] ✓ Sold {position['shares']:.2f} shares of {ticker} at ${price:.2f}, P&L: ${pnl:,.2f} ({pnl_pct:.2f}%)")

        self.trades.append({
            'Date': date,
            'Type': 'SELL',
            'Ticker': ticker,
            'Price': price,
            'Shares': position['shares'],
            'Value': sale_value,
            'Entry_Price': position['entry_price'],
            'P&L': pnl,
            'P&L_%': pnl_pct,
            'Days_Held': (date - position['entry_date']).days
        })

        del self.portfolio[ticker]

    def get_portfolio_value(self, date):
        """Calculate current portfolio value"""
        value = self.cash

        for ticker in self.portfolio:
            price = self.get_current_price(ticker, date)
            if price is not None:
                value += self.portfolio[ticker]['shares'] * price

        return value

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
        print(f"Total Trades:           {len(self.trades)}")

        if self.trades:
            sell_trades = [t for t in self.trades if t['Type'] == 'SELL']
            if sell_trades:
                wins = len([t for t in sell_trades if t['P&L'] > 0])
                losses = len([t for t in sell_trades if t['P&L'] < 0])
                win_rate = (wins / len(sell_trades) * 100) if sell_trades else 0
                avg_pnl = np.mean([t['P&L'] for t in sell_trades])

                print(f"Winning Trades:         {wins} ({win_rate:.1f}%)")
                print(f"Losing Trades:          {losses}")
                print(f"Average P&L per Trade:  ${avg_pnl:,.2f}")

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

        if self.trades:
            pd.DataFrame(self.trades).to_csv(f'{filename_prefix}_trades.csv', index=False)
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