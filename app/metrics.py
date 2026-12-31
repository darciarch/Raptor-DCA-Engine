# -*- coding: utf-8 -*-
import pandas as pd
import numpy as np
from typing import Dict, Any

def adjusted_returns(portfolio: pd.Series, contributed: pd.Series) -> pd.Series:
    """
    Günlük getiriler. O gün hesaba eklenen para kazanç sayılmaz.
    contributed: o güne kadar hesaba konan toplam para.
    """
    added = contributed.diff().fillna(0)
    previous = portfolio.shift(1)
    returns = (portfolio - added) / previous - 1.0
    return returns.where(previous > 0, 0.0)

def drawdown_series(returns: pd.Series) -> pd.Series:
    """Zirveden düşüş. Getirilerden hesaplanır; eklenen para düşüşü gizleyemez."""
    growth = (1.0 + returns).cumprod()
    return growth / growth.cummax() - 1.0

def monthly_returns(dates: pd.Series, returns: pd.Series) -> pd.Series:
    """Günlük getirileri ay ay birleştirir."""
    growth = pd.Series((1.0 + returns).to_numpy(), index=pd.DatetimeIndex(dates))
    return growth.resample("ME").prod() - 1.0

def periods_per_year(dates: pd.Series) -> int:
    """Kripto haftanın her günü, borsa yalnızca iş günleri işlem görür."""
    return 365 if (dates.dt.dayofweek >= 5).any() else 252

def calculate_metrics(equity_curve: pd.DataFrame, risk_free_rate: float = 0.02) -> Dict[str, Any]:
    """
    Calculates professional performance metrics.
    """
    if equity_curve.empty:
        return {}

    dates = equity_curve["date"]
    portfolio = equity_curve["portfolio"]
    contributed = equity_curve["contributed"]
    returns = adjusted_returns(portfolio, contributed)
    periods = periods_per_year(dates)

    # Total Return: kâr / (dönem başındaki değer + dönem içinde eklenen para)
    capital = portfolio.iloc[0] + contributed.iloc[-1] - contributed.iloc[0]
    total_return = portfolio.iloc[-1] / capital - 1.0 if capital > 0 else 0.0
    
    # CAGR
    years = (dates.iloc[-1] - dates.iloc[0]).days / 365.25
    cagr = (1.0 + total_return) ** (1 / years) - 1.0 if years > 0 else 0.0
    
    # Volatility (Annualized)
    volatility = returns.std() * np.sqrt(periods)
    
    # Sharpe Ratio
    excess_returns = returns - (risk_free_rate / periods)
    sharpe = (excess_returns.mean() / returns.std()) * np.sqrt(periods) if returns.std() > 0 else 0.0
    
    # Sortino Ratio: risk olarak yalnızca hedefin altında kalan günler sayılır
    downside_deviation = np.sqrt((excess_returns.clip(upper=0) ** 2).mean())
    sortino = (excess_returns.mean() / downside_deviation) * np.sqrt(periods) if downside_deviation > 0 else 0.0
    
    # Max Drawdown
    dd = drawdown_series(returns)
    max_dd = dd.min()
    
    # Win Rate
    win_rate = (returns > 0).mean()
    
    # Calmar Ratio
    calmar = cagr / abs(max_dd) if max_dd != 0 else 0.0
    
    # Best/Worst Month
    monthly = monthly_returns(dates, returns)
    
    return {
        "Total Return": total_return,
        "CAGR": cagr,
        "Volatility": volatility,
        "Sharpe Ratio": sharpe,
        "Sortino Ratio": sortino,
        "Calmar Ratio": calmar,
        "Max Drawdown": max_dd,
        "Avg Drawdown": dd.mean(),
        "Best Month": monthly.max(),
        "Worst Month": monthly.min(),
        "Win Rate": win_rate
    }

def calculate_investment_stats(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Calculates investment behavior statistics.
    """
    if "bought" not in df.columns or df.empty:
        return {"Avg Invest Amount": 0.0, "Invest Frequency (Days)": 0.0}
        
    # "bought": o gün yapılan alımların toplamı
    buys = df["bought"][df["bought"] > 0]
    
    if buys.empty:
        return {"Avg Invest Amount": 0.0, "Invest Frequency (Days)": 0.0}
        
    avg_buy = buys.mean()
    
    # Frequency: Average days between buys
    # We need the indices (dates) of the buys
    buy_dates = df.loc[buys.index, "date"]
    if len(buy_dates) > 1:
        avg_days = (buy_dates.iloc[-1] - buy_dates.iloc[0]).days / (len(buy_dates) - 1)
    else:
        avg_days = 0.0
        
    return {
        "Avg Invest Amount": avg_buy,
        "Invest Frequency (Days)": avg_days
    }

