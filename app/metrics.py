# -*- coding: utf-8 -*-
import pandas as pd
import numpy as np
from typing import Dict, Any

def calculate_metrics(equity_curve: pd.DataFrame, risk_free_rate: float = 0.02) -> Dict[str, Any]:
    """
    Calculates professional performance metrics.
    """
    if equity_curve.empty:
        return {}

    # Daily returns
    equity_curve["returns"] = equity_curve["portfolio"].pct_change().fillna(0)
    
    # Total Return
    start_val = equity_curve["portfolio"].iloc[0]
    end_val = equity_curve["portfolio"].iloc[-1]
    total_return = (end_val / start_val) - 1.0 if start_val > 0 else 0.0
    
    # CAGR
    days = (equity_curve["date"].iloc[-1] - equity_curve["date"].iloc[0]).days
    years = days / 365.25
    cagr = (end_val / start_val) ** (1 / years) - 1.0 if years > 0 and start_val > 0 else 0.0
    
    # Volatility (Annualized)
    volatility = equity_curve["returns"].std() * np.sqrt(252)
    
    # Sharpe Ratio
    excess_returns = equity_curve["returns"] - (risk_free_rate / 252)
    sharpe = (excess_returns.mean() / equity_curve["returns"].std()) * np.sqrt(252) if equity_curve["returns"].std() > 0 else 0.0
    
    # Sortino Ratio
    downside_returns = equity_curve["returns"][equity_curve["returns"] < 0]
    downside_std = downside_returns.std() * np.sqrt(252)
    sortino = (excess_returns.mean() / downside_std) * np.sqrt(252) if downside_std > 0 else 0.0
    
    # Max Drawdown
    dd = equity_curve["portfolio"] / equity_curve["portfolio"].cummax() - 1.0
    max_dd = dd.min()
    
    # Win Rate
    wins = equity_curve["returns"][equity_curve["returns"] > 0]
    win_rate = len(wins) / len(equity_curve["returns"]) if len(equity_curve["returns"]) > 0 else 0.0
    
    # Calmar Ratio
    calmar = cagr / abs(max_dd) if max_dd != 0 else 0.0
    
    # Best/Worst Month (approx)
    # Handle short periods where resampling might fail or return empty
    try:
        monthly_ret = equity_curve.set_index("date")["portfolio"].resample("ME").last().pct_change().fillna(0)
        best_month = monthly_ret.max() if not monthly_ret.empty else 0.0
        worst_month = monthly_ret.min() if not monthly_ret.empty else 0.0
    except:
        best_month = 0.0
        worst_month = 0.0
    
    return {
        "Total Return": total_return,
        "CAGR": cagr,
        "Volatility": volatility,
        "Sharpe Ratio": sharpe,
        "Sortino Ratio": sortino,
        "Calmar Ratio": calmar,
        "Max Drawdown": max_dd,
        "Avg Drawdown": dd.mean(),
        "Best Month": best_month,
        "Worst Month": worst_month,
        "Win Rate": win_rate
    }

def calculate_investment_stats(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Calculates investment behavior statistics.
    """
    if "invested" not in df.columns or df.empty:
        return {"Avg Invest Amount": 0.0, "Invest Frequency (Days)": 0.0}
        
    # Calculate daily changes in invested amount (buys)
    # We assume invested amount only goes up (buys) or stays same. 
    # If it goes down, it's a sell, but we are interested in 'Alım' (Buys).
    
    invested_diff = df["invested"].diff().fillna(0)
    buys = invested_diff[invested_diff > 0]
    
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

