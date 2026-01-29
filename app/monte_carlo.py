import numpy as np
import pandas as pd
from typing import List, Dict, Any

class MonteCarlo:
    def __init__(self, strategy_class, config: Dict[str, Any], market_data: pd.DataFrame):
        # We don't need strategy_class anymore for Bootstrapping method
        # We only need the market data to run the strategy ONCE initially
        # But since this class is called AFTER backtest, we ideally need the backtest results.
        # However, the current architecture runs MC separately.
        # So we will run the strategy ONCE to get the 'base returns', then bootstrap.
        
        self.strategy_class = strategy_class
        self.config = config
        self.market_data = market_data
        
    def run(self, n_simulations: int = 100) -> List[pd.DataFrame]:
        """
        Runs Vectorized Monte Carlo using Bootstrapping method.
        Instead of re-running the strategy logic (slow), we resample the returns (fast).
        """
        from .core import Engine
        
        # 1. Run Base Strategy ONCE to get the returns profile
        strategy = self.strategy_class(self.config)
        engine = Engine(strategy, cash=self.config.get("initial_invest_total", 10000.0))
        base_results = engine.run(self.market_data)
        
        if base_results.empty:
            return []

        # Calculate Daily Returns
        base_results['returns'] = base_results['portfolio'].pct_change().fillna(0)
        daily_returns = base_results['returns'].values
        dates = base_results['date'].values
        initial_equity = base_results['portfolio'].iloc[0]
        days = len(daily_returns)
        
        print(f"🚀 Running {n_simulations} Fast-Monte Carlo simulations on {days} days...")
        
        results = []
        
        # 2. Vectorized Generation (NumPy)
        # Generate random indices to pick returns from the history
        # Shape: (n_simulations, days)
        random_indices = np.random.randint(0, days, size=(n_simulations, days))
        
        # Pick returns based on indices
        simulated_returns = daily_returns[random_indices]
        
        # Calculate Cumulative Returns: Equity = Start * cumprod(1 + r)
        simulated_equity_curves = initial_equity * np.cumprod(1 + simulated_returns, axis=1)
        
        # 3. Convert back to DataFrames (Lightweight)
        for i in range(n_simulations):
            # Create a lightweight dataframe for the visualizer
            df = pd.DataFrame({
                'date': dates,
                'portfolio': simulated_equity_curves[i]
            })
            results.append(df)
            
        return results

    def get_summary(self, results: List[pd.DataFrame]) -> str:
        pass # Not used in new architecture, logic moved to visualizer