import yfinance as yf
import pandas as pd
from datetime import datetime, timezone
from app.repository import log_event

def prepare_market_data(df, fx_df, start_date=None, end_date=None):
    """
    Prepares market data for the Engine.
    Merges price data (df) with FX data (fx_df).
    Calculates 'dd' (Drawdown from peak).
    Ensures columns: date, close, usdtry, dd.
    """
    # Ensure date is datetime
    df['date'] = pd.to_datetime(df['date'])
    fx_df['date'] = pd.to_datetime(fx_df['date'])
    
    # Merge
    merged = pd.merge(df, fx_df, on='date', how='left')
    merged['usdtry'] = merged['usdtry'].fillna(1.0) # Default to 1.0 if missing
    
    # Filter by date
    if start_date:
        merged = merged[merged['date'] >= pd.to_datetime(start_date)]
    if end_date:
        merged = merged[merged['date'] <= pd.to_datetime(end_date)]
        
    merged = merged.sort_values('date').reset_index(drop=True)
    
    # Calculate Drawdown (Asset Price Drawdown)
    merged['peak'] = merged['close'].cummax()
    merged['dd'] = (merged['peak'] - merged['close']) / merged['peak']
    merged['dd'] = merged['dd'].fillna(0.0)
    
    # Select required columns
    required_cols = ['date', 'close', 'usdtry', 'dd']
    
    return merged[required_cols]

class MarketDataFetcher:
    def __init__(self, session_id, config):
        self.session_id = session_id
        self.ticker = config.get('ticker', 'BTC-USD')

    def fetch_daily_candles(self, days=5):
        """
        Fetches daily candles for the strategy execution.
        Returns a DataFrame with 'date' and 'close' columns.
        Strictly returns UTC naive datetimes for 'date'.
        """
        try:
            period = f"{days}d"
            # Fetch slightly more than needed, auto_adjust=True to silence warning and get adjusted close
            df = yf.download(self.ticker, period=period, interval="1d", progress=False, auto_adjust=True)
            
            if df.empty:
                log_event(self.session_id, f"No data for {self.ticker}", "WARNING")
                return None
            
            # Clean up MultiIndex if present (YFinance v0.2+)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            
            df = df.reset_index()
            df.columns = [c.lower() for c in df.columns]
            
            # Standardize column names
            if 'date' not in df.columns:
                for col in df.columns:
                    if 'date' in col.lower():
                        df = df.rename(columns={col: 'date'})
                        break
            
            if 'close' not in df.columns:
                 if 'adj close' in df.columns:
                     df = df.rename(columns={'adj close': 'close'})
                 elif 'close' in df.columns:
                     pass 
            
            if "close" not in df.columns or "date" not in df.columns:
                log_event(self.session_id, f"Missing columns in data: {df.columns}", "ERROR")
                return None

            # STRICT UTC CONVERSION
            df["date"] = pd.to_datetime(df["date"])
            
            if df["date"].dt.tz is not None:
                df["date"] = df["date"].dt.tz_convert(timezone.utc).dt.tz_localize(None)
                
            # Yahoo bazen son günü fiyatsız gönderir
            df = df.dropna(subset=["close"]).sort_values("date")
            return df
        except Exception as e:
            log_event(self.session_id, f"Fetch Error: {e}", "ERROR")
            return None

    def get_realtime_price(self):
        """Fetches the current realtime price for P&L updates."""
        try:
            # Fetch 1m data for the last day to get the very latest price
            rt_df = yf.download(self.ticker, period="1d", interval="1m", progress=False, auto_adjust=True)
            if rt_df.empty:
                return None
            
            # Handle MultiIndex/Series
            if 'Close' in rt_df.columns:
                close_val = rt_df['Close'].dropna().iloc[-1]
            elif 'close' in rt_df.columns:
                close_val = rt_df['close'].iloc[-1]
            else:
                if isinstance(rt_df.columns, pd.MultiIndex):
                     val = rt_df.xs('Close', axis=1, level=0, drop_level=False)
                     if not val.empty:
                         close_val = val.iloc[-1].values[0]
                     else:
                         return None
                else:
                    return None

            if isinstance(close_val, pd.Series):
                 current_price = float(close_val.iloc[0])
            else:
                 current_price = float(close_val)
                 
            return current_price
        except Exception as e:
            print(f"Realtime Price Error for {self.ticker}: {e}")
            return None
