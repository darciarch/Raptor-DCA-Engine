# -*- coding: utf-8 -*-
import pandas as pd
import numpy as np

class Indicators:
    def __init__(self, prices: pd.Series):
        self.prices = prices

    def SMA(self, period: int) -> pd.Series:
        return self.prices.rolling(window=period).mean()

    def EMA(self, period: int) -> pd.Series:
        return self.prices.ewm(span=period, adjust=False).mean()

    def RSI(self, period: int = 14) -> pd.Series:
        delta = self.prices.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        return 100 - (100 / (1 + rs))

    def BollingerBands(self, period: int = 20, std_dev: float = 2.0):
        sma = self.SMA(period)
        std = self.prices.rolling(window=period).std()
        upper = sma + (std * std_dev)
        lower = sma - (std * std_dev)
        return upper, sma, lower

    def MACD(self, fast: int = 12, slow: int = 26, signal: int = 9):
        exp1 = self.EMA(fast)
        exp2 = self.EMA(slow)
        macd = exp1 - exp2
        signal_line = macd.ewm(span=signal, adjust=False).mean()
        return macd, signal_line

    def EWMA_Vol(self, lambda_param: float = 0.94) -> pd.Series:
        """
        Calculate Exponential Weighted Moving Average Volatility.
        Formula: sigma_t^2 = (1-lambda) * r_t^2 + lambda * sigma_{t-1}^2
        Returns annualized volatility (sigma_d * sqrt(252)).
        """
        returns = np.log(self.prices / self.prices.shift(1)).fillna(0)
        squared_returns = returns ** 2
        
        # Pandas ewm uses alpha = 1 - lambda for 'com' or directly 'alpha'
        # alpha = 1 - lambda
        # span = (2 - alpha) / alpha
        # For lambda=0.94, alpha=0.06.
        # We can use ewm(alpha=1-lambda, adjust=False) which implements exactly the recursive formula.
        
        variance = squared_returns.ewm(alpha=1-lambda_param, adjust=False).mean()
        daily_vol = np.sqrt(variance)
        return daily_vol * np.sqrt(252)

    def ZScore_Velocity(self, window: int = 3, lambda_param: float = 0.94) -> pd.Series:
        """
        Calculate Z-Score of velocity.
        r3 = ln(Pt / Pt-3)
        sigma_d = EWMA daily vol (not annualized)
        z = |r3| / sigma_d
        """
        # 3-day log return
        r3 = np.log(self.prices / self.prices.shift(window)).fillna(0)
        
        # Daily EWMA Vol (not annualized)
        returns = np.log(self.prices / self.prices.shift(1)).fillna(0)
        variance = (returns ** 2).ewm(alpha=1-lambda_param, adjust=False).mean()
        daily_vol = np.sqrt(variance)
        
        # Avoid division by zero
        daily_vol = daily_vol.replace(0, np.nan).ffill().fillna(0.01)
        
        z_score = np.abs(r3) / daily_vol
        return z_score
