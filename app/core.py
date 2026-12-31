# -*- coding: utf-8 -*-
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Union
import pandas as pd
import numpy as np

@dataclass
class Portfolio:
    cash: float = 0.0
    invested_usd: float = 0.0
    cost_basis: float = 0.0  # Eldeki birimlerin maliyeti; satışta orantılı azalır
    units: float = 0.0
    total_contributed: float = 0.0
    external_topups: float = 0.0
    interest_earned: float = 0.0
    fee_paid: float = 0.0
    
    @property
    def equity_value(self) -> float:
        # This needs current price, which will be updated externally or passed in
        return 0.0 # Placeholder, logic handled in Engine usually or updated context

from .indicators import Indicators

@dataclass
class Context:
    """Holds the current state of the backtest."""
    date: pd.Timestamp
    price: float
    fx_rate: float
    drawdown: float
    portfolio: Portfolio
    I: Any  # Changed to Any to support ProxyIndicators
    data: Dict[str, Any] = field(default_factory=dict)
    history: Optional[pd.DataFrame] = None 
    state: Dict[str, Any] = field(default_factory=dict) # Persistent state for Stateless Engine

class Strategy(ABC):
    def __init__(self, config: Dict[str, Any]):
        self.config = config

    @abstractmethod
    def next(self, ctx: Context) -> List[Dict[str, Any]]:
        pass

    def on_start(self):
        pass

    def dump_state(self) -> Dict[str, Any]:
        """Canlı oturumda iki güncelleme arasında saklanacak durum."""
        return {}

    def load_state(self, state: Dict[str, Any]):
        pass

    def on_finish(self, result: Any):
        pass

    @classmethod
    def get_parameters(cls) -> List[Dict[str, Any]]:
        """
        Returns a list of parameter definitions for the UI.
        """
        return [
            {
                "name": "ticker",
                "type": "text",
                "label": "Asset Ticker",
                "default": "BTC-USD",
                "description": "Yahoo Finance Ticker (e.g. BTC-USD, SPY)."
            }
        ]

class Engine:
    def __init__(self, strategy: Strategy, cash: float = 0.0, bond_yield_pa: float = 0.0):
        self.strategy = strategy
        self.initial_cash = cash
        self.bond_yield_pa = bond_yield_pa
        self.portfolio = Portfolio(cash=cash, total_contributed=cash)
        self.records = []

    def run(self, market_data: pd.DataFrame):
        monthly_yield = (1.0 + self.bond_yield_pa) ** (1.0 / 12.0) - 1.0
        
        market_data = market_data.sort_values("date").reset_index(drop=True)
        market_data["ym"] = market_data["date"].dt.to_period("M")
        
        self.strategy.on_start()
        
        # Persistent state for backtesting
        state = {}
        
        # --- Vectorization Setup ---
        # 1. Initialize Indicators with FULL history once
        full_indicators = Indicators(market_data["close"])
        
        # 2. Cache for calculated series (Lazy Loading)
        # Keys: "SMA_200", "RSI_14", etc. Values: pd.Series
        indicator_cache = {}
        
        class ProxyIndicators:
            """
            Wraps the main Indicators object to provide O(1) access to pre-calculated values.
            Calculates the full series on first access (Lazy) and caches it.
            """
            def __init__(self, index):
                self.i = index
                
            def SMA(self, period: int) -> float:
                key = f"SMA_{period}"
                if key not in indicator_cache:
                    indicator_cache[key] = full_indicators.SMA(period)
                return indicator_cache[key].iloc[self.i]

            def EMA(self, period: int) -> float:
                key = f"EMA_{period}"
                if key not in indicator_cache:
                    indicator_cache[key] = full_indicators.EMA(period)
                return indicator_cache[key].iloc[self.i]

            def RSI(self, period: int = 14) -> float:
                key = f"RSI_{period}"
                if key not in indicator_cache:
                    indicator_cache[key] = full_indicators.RSI(period)
                return indicator_cache[key].iloc[self.i]

            def BollingerBands(self, period: int = 20, std_dev: float = 2.0):
                key = f"BB_{period}_{std_dev}"
                if key not in indicator_cache:
                    indicator_cache[key] = full_indicators.BollingerBands(period, std_dev)
                # Returns tuple (upper, sma, lower)
                upper, sma, lower = indicator_cache[key]
                return upper.iloc[self.i], sma.iloc[self.i], lower.iloc[self.i]

            def MACD(self, fast: int = 12, slow: int = 26, signal: int = 9):
                key = f"MACD_{fast}_{slow}_{signal}"
                if key not in indicator_cache:
                    indicator_cache[key] = full_indicators.MACD(fast, slow, signal)
                macd, sig = indicator_cache[key]
                return macd.iloc[self.i], sig.iloc[self.i]

            def EWMA_Vol(self, lambda_param: float = 0.94) -> float:
                key = f"EWMA_{lambda_param}"
                if key not in indicator_cache:
                    indicator_cache[key] = full_indicators.EWMA_Vol(lambda_param)
                return indicator_cache[key].iloc[self.i]

            def ZScore_Velocity(self, window: int = 3, lambda_param: float = 0.94) -> float:
                key = f"ZScore_{window}_{lambda_param}"
                if key not in indicator_cache:
                    indicator_cache[key] = full_indicators.ZScore_Velocity(window, lambda_param)
                return indicator_cache[key].iloc[self.i]

        # ---------------------------

        for i, row in market_data.iterrows():
            current_date = row["date"]
            price = float(row["close"])
            fx = float(row["usdtry"])
            dd = float(row["dd"])
            
            # Use ProxyIndicators with current index
            ctx = Context(
                date=current_date,
                price=price,
                fx_rate=fx,
                drawdown=dd,
                portfolio=self.portfolio,
                I=ProxyIndicators(i),
                history=None, # Optimization: Don't pass full history unless requested
                state=state
            )
            
            actions = self.strategy.next(ctx)
            
            step_invested = 0.0
            step_fee = 0.0
            extra_events = []
            
            for action in actions:
                act_type = action.get("type")
                amount = float(action.get("amount", 0.0))
                
                if act_type == "buy" and amount > 0:
                    # Execute Buy
                    spent = self._spend_cash(amount, allow_negative=self.strategy.config.get("allow_negative_cash", False))
                    if spent > 0:
                        units_bought = spent / price
                        self.portfolio.units += units_bought
                        self.portfolio.invested_usd += spent
                        self.portfolio.cost_basis += spent
                        step_invested += spent
                        
                        # Fee handling
                        fee = float(action.get("fee", 0.0))
                        if fee > 0:
                            fee_paid = self._spend_cash(fee, allow_negative=self.strategy.config.get("allow_negative_cash", False))
                            self.portfolio.fee_paid += fee_paid
                            step_fee += fee_paid
                            
                        if "metadata" in action:
                            extra_events.append(action["metadata"])
                            
                elif act_type == "sell" and amount > 0:
                    # Execute Sell (Amount is USD value to sell)
                    units_to_sell = amount / price
                    if units_to_sell > self.portfolio.units:
                        units_to_sell = self.portfolio.units # Cap at max
                    
                    if units_to_sell > 0:
                        revenue = units_to_sell * price
                        self.portfolio.cost_basis *= 1.0 - units_to_sell / self.portfolio.units
                        self.portfolio.units -= units_to_sell
                        self.portfolio.cash += revenue
                        
                        # invested_usd tüm alımların toplamıdır, satışta azalmaz.
                        # Ortalama maliyet için cost_basis kullanılır.

                        if "metadata" in action:
                            extra_events.append(action["metadata"])

            # Calculate values
            equity_val = self.portfolio.units * price
            port_val = equity_val + self.portfolio.cash
            
            # Record state
            self.records.append({
                "date": current_date,
                "price": price,
                "usdtry": fx,
                "drawdown": dd,
                "invested": self.portfolio.invested_usd,
                "bought": step_invested,
                "contributed": self.portfolio.total_contributed,
                "fee": step_fee,
                "cash": self.portfolio.cash,
                "equity": equity_val,
                "portfolio": port_val,
                "events": extra_events
            })
            
            # Monthly Interest
            is_last_day_of_month = False
            if i == len(market_data) - 1:
                is_last_day_of_month = True
            else:
                next_ym = market_data.iloc[i+1]["ym"]
                if next_ym != row["ym"]:
                    is_last_day_of_month = True
            
            # İlk gün faiz işlemez; para hesaba yeni girdi
            if i > 0 and is_last_day_of_month and self.portfolio.cash > 0 and monthly_yield != 0:
                interest = self.portfolio.cash * monthly_yield
                self.portfolio.cash += interest
                self.portfolio.interest_earned += interest
                # Update last record with new cash/portfolio values
                self.records[-1]["cash"] = self.portfolio.cash
                self.records[-1]["portfolio"] = self.records[-1]["equity"] + self.portfolio.cash
                self.records[-1]["interest"] = interest
            else:
                self.records[-1]["interest"] = 0.0

        self.strategy.on_finish(self.records)
        return pd.DataFrame(self.records)

    def _spend_cash(self, amount: float, allow_negative: bool = False) -> float:
        if amount <= 0: return 0.0
        
        available = max(self.portfolio.cash, 0.0)
        if available >= amount:
            self.portfolio.cash -= amount
            return amount
        
        deficit = amount - available
        if allow_negative:
            # Simulate topping up the account before spending so cash does not go negative
            if deficit > 0:
                self.portfolio.cash += deficit
                self.portfolio.total_contributed += deficit
                self.portfolio.external_topups += deficit
            self.portfolio.cash -= amount
            return amount
            
        if available > 0:
            self.portfolio.cash -= available
            return available
            
        return 0.0
