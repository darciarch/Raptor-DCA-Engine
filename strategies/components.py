import numpy as np
import pandas as pd
from typing import Dict, Any, List, Optional

# --- Interfaces / Types ---
# We assume 'ctx' is the Context object passed from core.py

class Component:
    """Base class for strategy components."""
    # Canlı oturumda iki güncelleme arasında saklanacak alanlar (JSON'a yazılabilmeli)
    state_fields = ()

    def __init__(self, config: Dict[str, Any]):
        self.enabled = False
        self.config = config

    @classmethod
    def get_parameters(cls) -> List[Dict[str, Any]]:
        return []

    def update(self, ctx) -> None:
        """Called every tick to update internal state (indicators, etc)."""
        pass

    def generate_actions(self, ctx) -> List[Dict[str, Any]]:
        """Called every tick to generate buy/sell actions."""
        return []

    def dump_state(self) -> Dict[str, Any]:
        return {name: getattr(self, name) for name in self.state_fields} if self.enabled else {}

    def load_state(self, state: Dict[str, Any]) -> None:
        for name, value in state.items():
            setattr(self, name, value)

# --- 1. Regime Detection ---
class RegimeDetector(Component):
    # ... (init methods same) ...
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.enabled = config.get("enable_regime", True)
        if self.enabled:
            self.ma_fast = int(config.get("ma_fast", 50))
            self.ma_slow = int(config.get("ma_slow", 200))
            self.rsi_period = int(config.get("rsi_period", 14))
            self.rsi_bull = float(config.get("rsi_bull", 55.0))
            self.rsi_bear = float(config.get("rsi_bear", 45.0))
            self.vol_lambda = float(config.get("vol_lambda", 0.94))
            self.sigma_floor = float(config.get("sigma_floor", 0.08))
            self.sigma_cap = float(config.get("sigma_cap", 0.40))
            
            # State
            self.regime = "Neutral"
            self.volatility = 0.20 # Initial guess
            self.prices = []

    @classmethod
    def get_parameters(cls) -> List[Dict[str, Any]]:
        category = "Market Regime"
        return [
            {
                "name": "enable_regime",
                "type": "boolean",
                "label": "Enable Regime Detection",
                "default": True,
                "description": "Adjust parameters based on market regime.",
                "category": category
            },
            {"name": "ma_fast", "type": "number", "label": "Fast MA", "default": 50, "dependency": {"name": "enable_regime", "value": True}, "category": category},
            {"name": "ma_slow", "type": "number", "label": "Slow MA", "default": 200, "dependency": {"name": "enable_regime", "value": True}, "category": category},
            {"name": "rsi_period", "type": "number", "label": "RSI Period", "default": 14, "dependency": {"name": "enable_regime", "value": True}, "category": category},
            {"name": "rsi_bull", "type": "number", "label": "RSI Bull", "default": 55.0, "dependency": {"name": "enable_regime", "value": True}, "category": category},
            {"name": "rsi_bear", "type": "number", "label": "RSI Bear", "default": 45.0, "dependency": {"name": "enable_regime", "value": True}, "category": category},
            {"name": "vol_lambda", "type": "number", "label": "Vol Lambda", "default": 0.94, "dependency": {"name": "enable_regime", "value": True}, "category": category},
            {"name": "sigma_floor", "type": "number", "label": "Vol Floor", "default": 0.08, "dependency": {"name": "enable_regime", "value": True}, "category": category},
            {"name": "sigma_cap", "type": "number", "label": "Vol Cap", "default": 0.40, "dependency": {"name": "enable_regime", "value": True}, "category": category},
        ]
    
    # ... (update method same) ...
    def update(self, ctx):
        if not self.enabled: return
        
        price = ctx.price
        self.prices.append(price)
        
        if len(self.prices) < self.ma_slow:
            return

        series = pd.Series(self.prices)
        ma_fast_val = series.rolling(self.ma_fast).mean().iloc[-1]
        ma_slow_val = series.rolling(self.ma_slow).mean().iloc[-1]
        
        delta = series.diff()
        gain = (delta.where(delta > 0, 0)).rolling(self.rsi_period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(self.rsi_period).mean()
        rs = gain / loss
        rsi_val = 100 - (100 / (1 + rs)).iloc[-1]
        
        if len(self.prices) > 1:
            ret = np.log(self.prices[-1] / self.prices[-2])
            ret_sq = ret**2
            self.volatility = self.vol_lambda * self.volatility + (1 - self.vol_lambda) * ret_sq
        
        ann_vol = np.sqrt(self.volatility * 252)
        ann_vol = max(self.sigma_floor, min(self.sigma_cap, ann_vol))
        
        if price > ma_slow_val and rsi_val > self.rsi_bull:
            self.regime = "Bull"
        elif price < ma_slow_val and rsi_val < self.rsi_bear:
            self.regime = "Bear"
        else:
            self.regime = "Neutral"

# --- 2. Velocity Filter ---
class VelocityFilter(Component):
    # ... (init same) ...
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.enabled = config.get("enable_velocity", True)
        if self.enabled:
            self.z_c = float(config.get("vel_z_c", 4.0))
            self.sigma = float(config.get("vel_sigma", 1.1))
            self.m_min = float(config.get("vel_m_min", 0.8))
            self.prices = []
            self.returns = []

    @classmethod
    def get_parameters(cls) -> List[Dict[str, Any]]:
        category = "Velocity Filter"
        return [
            {
                "name": "enable_velocity",
                "type": "boolean",
                "label": "Enable Velocity Filter",
                "default": True,
                "description": "Reduce buy size during crashes.",
                "category": category
            },
            {"name": "vel_z_c", "type": "number", "label": "Velocity Z_c", "default": 4.0, "dependency": {"name": "enable_velocity", "value": True}, "category": category},
            {"name": "vel_sigma", "type": "number", "label": "Velocity Sigma", "default": 1.1, "dependency": {"name": "enable_velocity", "value": True}, "category": category},
            {"name": "vel_m_min", "type": "number", "label": "Velocity Min Mult", "default": 0.8, "dependency": {"name": "enable_velocity", "value": True}, "category": category},
        ]
    
    # ... (get_multiplier same) ...
    def get_multiplier(self, ctx) -> float:
        if not self.enabled: return 1.0
        
        price = ctx.price
        self.prices.append(price)
        if len(self.prices) < 2: return 1.0
        
        ret = np.log(self.prices[-1] / self.prices[-2])
        self.returns.append(ret)
        
        if len(self.returns) < 30: return 1.0
        
        mu = np.mean(self.returns[-30:])
        std = np.std(self.returns[-30:])
        if std == 0: return 1.0
        
        z = abs(ret - mu) / std
        
        alpha = 1.0 - self.m_min
        m = 1.0 - alpha * np.exp( -((z - self.z_c)**2) / (2 * self.sigma**2) )
        
        return max(self.m_min, m)

# --- 3. Initial Investment ---
class InitialInvestor(Component):
    state_fields = ("start_month", "invested_tranches")

    # ... (init same) ...
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.enabled = config.get("initial_invest_enabled", True)
        if self.enabled:
            self.total = float(config.get("initial_invest_total", 10000.0))
            self.tranches = int(config.get("initial_invest_tranches", 4))
            self.schedule_str = config.get("initial_invest_schedule_str", "1,2,3,4")
            
            self.schedule = [int(x.strip()) for x in self.schedule_str.split(",") if x.strip()]
            self.amount_per_tranche = self.total / self.tranches if self.tranches > 0 else 0
            
            self.start_month = None  # yıl * 12 + ay
            self.invested_tranches = []

    @classmethod
    def get_parameters(cls) -> List[Dict[str, Any]]:
        category = "Initial Investment"
        return [
            {
                "name": "initial_invest_enabled",
                "type": "boolean",
                "label": "Enable Initial Investment",
                "default": True,
                "description": "Lump sum split into tranches.",
                "category": category
            },
            {"name": "initial_invest_total", "type": "number", "label": "Initial Capital", "default": 10000.0, "dependency": {"name": "initial_invest_enabled", "value": True}, "category": category},
            {"name": "initial_invest_tranches", "type": "number", "label": "Tranches", "default": 4, "dependency": {"name": "initial_invest_enabled", "value": True}, "category": category},
            {"name": "initial_invest_schedule_str", "type": "text", "label": "Schedule (Months)", "default": "1,2,3,4", "dependency": {"name": "initial_invest_enabled", "value": True}, "category": category},
        ]
    
    # ... (generate_actions same) ...
    def generate_actions(self, ctx) -> List[Dict[str, Any]]:
        if not self.enabled: return []
        
        current_month = ctx.date.year * 12 + ctx.date.month
        if self.start_month is None:
            self.start_month = current_month
            
        months_passed = current_month - self.start_month + 1
        
        actions = []
        if months_passed in self.schedule and months_passed not in self.invested_tranches:
            actions.append({
                "type": "buy",
                "amount": self.amount_per_tranche,
                "reason": f"Tranche Month {months_passed}"
            })
            self.invested_tranches.append(months_passed)
            
        return actions

# --- 4. Drawdown Buyer (Extra Buys) ---
class DrawdownBuyer(Component):
    state_fields = ("peak_price", "rules")

    # ... (init same) ...
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.enabled = config.get("enable_extra_buys", True)
        if self.enabled:
            self.thresholds_str = config.get("extra_buy_thresholds_str", "-0.1,-0.2,-0.3")
            self.thresholds = [float(x.strip()) for x in self.thresholds_str.split(",") if x.strip()]
            self.require_recovery = config.get("extra_buy_require_recovery", True)
            self.require_new_low = config.get("extra_buy_require_new_low", True)
            
            self.formula_type = config.get("extra_buy_formula_type", "power")
            self.f_a0 = float(config.get("formula_a0", 500.0))
            self.f_mmax = float(config.get("formula_mmax", 4.0))
            self.f_dmin = float(config.get("formula_dmin", 0.05))
            self.f_dmax = float(config.get("formula_dmax", 0.35))
            self.f_power = float(config.get("formula_power", 1.0))
            
            self.peak_price = 0.0
            self.rules = [
                {"threshold": th, "below": False, "last_trigger_dd": None}
                for th in sorted(self.thresholds)
            ]

    @classmethod
    def get_parameters(cls) -> List[Dict[str, Any]]:
        category = "Drawdown Buys"
        return [
            {
                "name": "enable_extra_buys",
                "type": "boolean",
                "label": "Enable Extra Buys",
                "default": True,
                "description": "Buy on drawdown thresholds.",
                "category": category
            },
            {"name": "extra_buy_thresholds_str", "type": "text", "label": "Thresholds", "default": "-0.1, -0.2, -0.3", "dependency": {"name": "enable_extra_buys", "value": True}, "category": category},
            {"name": "extra_buy_require_recovery", "type": "boolean", "label": "Require Recovery", "default": True, "dependency": {"name": "enable_extra_buys", "value": True}, "category": category},
            {"name": "extra_buy_require_new_low", "type": "boolean", "label": "Require New Low", "default": True, "dependency": {"name": "enable_extra_buys", "value": True}, "category": category},
            {"name": "extra_buy_formula_type", "type": "select", "options": ["power", "constant"], "label": "Formula", "default": "power", "dependency": {"name": "enable_extra_buys", "value": True}, "category": category},
            {"name": "formula_a0", "type": "number", "label": "Base Amount", "default": 500.0, "dependency": {"name": "enable_extra_buys", "value": True}, "category": category},
            {"name": "formula_mmax", "type": "number", "label": "Max Mult", "default": 4.0, "dependency": {"name": "enable_extra_buys", "value": True}, "category": category},
            {"name": "formula_dmin", "type": "number", "label": "Depth Min", "default": 0.05, "dependency": {"name": "enable_extra_buys", "value": True}, "category": category},
            {"name": "formula_dmax", "type": "number", "label": "Depth Max", "default": 0.35, "dependency": {"name": "enable_extra_buys", "value": True}, "category": category},
            {"name": "formula_power", "type": "number", "label": "Power", "default": 1.0, "dependency": {"name": "enable_extra_buys", "value": True}, "category": category},
        ]
    
    # ... (generate_actions and _calculate_amount same) ...
    def generate_actions(self, ctx) -> List[Dict[str, Any]]:
        if not self.enabled: return []
        
        price = ctx.price
        if self.peak_price == 0 or price > self.peak_price:
            self.peak_price = price
            
        dd = (price - self.peak_price) / self.peak_price if self.peak_price > 0 else 0.0
        
        actions = []
        for rule in self.rules:
            th = rule["threshold"]
            
            if dd < th:
                should_buy = False
                if not rule['below']:
                    rule['below'] = True
                    should_buy = True
                
                if self.require_new_low and rule['last_trigger_dd'] is not None:
                    if dd >= rule['last_trigger_dd']:
                        should_buy = False
                        
                if should_buy:
                    amt = self._calculate_amount(dd)
                    actions.append({
                        "type": "buy",
                        "amount": amt,
                        "reason": f"Drawdown {dd:.1%}"
                    })
                    rule['last_trigger_dd'] = dd
            else:
                if self.require_recovery:
                    rule['below'] = False
                    
        return actions

    def _calculate_amount(self, dd: float) -> float:
        if self.formula_type == "constant":
            return self.f_a0
        
        depth = abs(dd)
        if depth < self.f_dmin: return self.f_a0
        
        eff_depth = min(depth, self.f_dmax)
        progress = (eff_depth - self.f_dmin) / (self.f_dmax - self.f_dmin)
        mult = 1.0 + (self.f_mmax - 1.0) * (progress ** self.f_power)
        return self.f_a0 * mult

# --- 5. Grid Engine ---
class GridEngine(Component):
    state_fields = ("peak_price", "last_trigger_d")

    # ... (init same) ...
    def __init__(self, config: Dict[str, Any], velocity_filter: Optional[VelocityFilter] = None):
        super().__init__(config)
        self.enabled = config.get("enable_grid", True)
        self.velocity_filter = velocity_filter
        
        if self.enabled:
            self.initial_capital = float(config.get("initial_invest_total", 10000.0))
            self.d0 = float(config.get("initial_d0", 0.10))
            self.s = float(config.get("initial_s", 0.05))
            self.q = float(config.get("initial_q", 1.5))
            
            self.peak_price = 0.0
            self.last_trigger_d = 0.0

    @classmethod
    def get_parameters(cls) -> List[Dict[str, Any]]:
        category = "Adaptive Grid"
        return [
            {
                "name": "enable_grid",
                "type": "boolean",
                "label": "Enable Adaptive Grid",
                "default": True,
                "description": "Buy continuously as price drops.",
                "category": category
            },
            {"name": "initial_d0", "type": "number", "label": "Grid Start (d0)", "default": 0.10, "dependency": {"name": "enable_grid", "value": True}, "category": category},
            {"name": "initial_s", "type": "number", "label": "Grid Step (s)", "default": 0.05, "dependency": {"name": "enable_grid", "value": True}, "category": category},
            {"name": "initial_q", "type": "number", "label": "Grid Power (q)", "default": 1.5, "dependency": {"name": "enable_grid", "value": True}, "category": category},
        ]
    
    # ... (generate_actions same) ...
    def generate_actions(self, ctx) -> List[Dict[str, Any]]:
        if not self.enabled: return []
        
        price = ctx.price
        if self.peak_price == 0 or price > self.peak_price:
            self.peak_price = price
            
        D = (self.peak_price - price) / self.peak_price if self.peak_price > 0 else 0.0
        
        actions = []
        X = max(0.0001, 0.25 * self.s)
        
        should_buy = False
        if D > self.d0:
            if self.last_trigger_d == 0.0:
                should_buy = True
            elif D > (self.last_trigger_d + X):
                should_buy = True
        
        if should_buy:
            f_current = self._calc_allocation(D)
            f_prev = self._calc_allocation(self.last_trigger_d)
            delta_f = f_current - f_prev
            
            if delta_f > 0:
                raw_ticket = self.initial_capital * delta_f
                
                if self.velocity_filter:
                    m = self.velocity_filter.get_multiplier(ctx)
                    raw_ticket *= m
                
                if raw_ticket > 10.0:
                    actions.append({
                        "type": "buy",
                        "amount": raw_ticket,
                        "reason": f"Grid D={D:.1%}"
                    })
                    self.last_trigger_d = D
                    
        return actions

    def _calc_allocation(self, d: float) -> float:
        if d < self.d0: return 0.0
        nd = (d - self.d0) / (0.8 - self.d0)
        if nd < 0: return 0.0
        if nd > 1: nd = 1.0
        return nd ** (1.0 / self.q)

# --- 6. Harvest Module ---
class HarvestModule(Component):
    state_fields = ("levels",)

    # ... (init same) ...
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.enabled = config.get("enable_harvest", True)
        if self.enabled:
            self.step = float(config.get("harvest_step", 0.10))
            self.sell_pct = float(config.get("harvest_sell_pct", 0.05))
            self.levels = []

    @classmethod
    def get_parameters(cls) -> List[Dict[str, Any]]:
        category = "Harvesting"
        return [
            {
                "name": "enable_harvest",
                "type": "boolean",
                "label": "Enable Harvesting",
                "default": True,
                "description": "Sell as price rises.",
                "category": category
            },
            {"name": "harvest_step", "type": "number", "label": "Harvest Step", "default": 0.10, "dependency": {"name": "enable_harvest", "value": True}, "category": category},
            {"name": "harvest_sell_pct", "type": "number", "label": "Sell %", "default": 0.05, "dependency": {"name": "enable_harvest", "value": True}, "category": category},
        ]
    
    # ... (on_buy and generate_actions same) ...
    def on_buy(self, price: float):
        if not self.enabled: return
        self.levels.append(price * (1.0 + self.step))
        self.levels.sort()

    def generate_actions(self, ctx) -> List[Dict[str, Any]]:
        if not self.enabled: return []
        
        price = ctx.price
        actions = []
        
        if self.levels and price >= self.levels[0]:
            crossed = [l for l in self.levels if price >= l]
            if crossed:
                units = ctx.portfolio.units
                to_sell = units * self.sell_pct * len(crossed)
                
                if to_sell > 0:
                    actions.append({
                        "type": "sell",
                        "amount": to_sell * price,
                        "reason": "Harvest"
                    })
                    self.levels = [l for l in self.levels if price < l]
                    
        return actions
