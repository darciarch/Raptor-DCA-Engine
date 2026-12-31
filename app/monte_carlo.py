import numpy as np
import pandas as pd
from typing import List

from app.metrics import adjusted_returns

class MonteCarlo:
    def __init__(self, base_results: pd.DataFrame):
        # Backtest'in günlük sonuçları; strateji yeniden çalıştırılmaz
        self.base_results = base_results
        
    def run(self, n_simulations: int = 100) -> List[pd.DataFrame]:
        """
        Runs Monte Carlo using Bootstrapping method.
        Instead of re-running the strategy logic (slow), we resample the returns (fast).
        """
        days = len(self.base_results)
        if days < 2:
            return []

        portfolio = self.base_results['portfolio']
        contributed = self.base_results['contributed']
        dates = self.base_results['date'].values
        daily_returns = adjusted_returns(portfolio, contributed).to_numpy()
        added = contributed.diff().fillna(0).to_numpy()
        
        print(f"🚀 Running {n_simulations} Fast-Monte Carlo simulations on {days} days...")
        
        # İlk günün getirisi yoktur; seçim diğer günlerden yapılır
        random_indices = np.random.randint(1, days, size=(n_simulations, days))
        simulated_returns = daily_returns[random_indices]
        
        # Eklenen para, gerçekte eklendiği gün hesaba girer.
        # Böylece sonuçlar backtest'in son değeriyle karşılaştırılabilir.
        values = np.empty((n_simulations, days))
        values[:, 0] = portfolio.iloc[0]
        for day in range(1, days):
            values[:, day] = values[:, day - 1] * (1 + simulated_returns[:, day]) + added[day]
        
        return [pd.DataFrame({'date': dates, 'portfolio': path}) for path in values]
