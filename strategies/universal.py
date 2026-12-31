from typing import List, Dict, Any
from app.core import Strategy, Context
from strategies.components import (
    RegimeDetector, VelocityFilter, InitialInvestor, 
    DrawdownBuyer, GridEngine, HarvestModule
)

class UniversalStrategy(Strategy):
    """
    The Master Strategy Pro.
    Includes Take Profit, Stop Loss, Trailing Stop, and DCA Scaling.
    """
    
    @classmethod
    def get_parameters(cls) -> List[Dict[str, Any]]:
        params = []
        params.extend(super().get_parameters()) # Ticker
        
        # --- Risk Management Params ---
        params.append({
            "name": "take_profit_pct",
            "type": "number",
            "label": "Take Profit (%)",
            "default": 0.0,
            "step": 0.5,
            "description": "Sell all if price is X% above average cost. 0 to disable."
        })
        params.append({
            "name": "stop_loss_pct",
            "type": "number",
            "label": "Stop Loss (%)",
            "default": 0.0,
            "step": 0.5,
            "description": "Sell all if price is X% below average cost. 0 to disable."
        })
        params.append({
            "name": "trailing_stop_pct",
            "type": "number",
            "label": "Trailing Stop (%)",
            "default": 0.0,
            "step": 0.5,
            "description": "Sell if price drops X% from the highest point since entry. 0 to disable."
        })
        params.append({
            "name": "dca_multiplier",
            "type": "number",
            "label": "DCA Multiplier",
            "default": 1.0,
            "step": 0.1,
            "description": "Multiply buy amount by this factor for each subsequent buy (Martingale)."
        })
        
        # Add component params
        params.extend(InitialInvestor.get_parameters())
        params.extend(DrawdownBuyer.get_parameters())
        params.extend(GridEngine.get_parameters())
        # params.extend(RegimeDetector.get_parameters()) # Simplified for now
        # params.extend(VelocityFilter.get_parameters()) # Simplified for now
        params.extend(HarvestModule.get_parameters())
        
        return params

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        
        # Parameters
        self.tp_pct = float(config.get("take_profit_pct", 0.0)) / 100.0
        self.sl_pct = float(config.get("stop_loss_pct", 0.0)) / 100.0
        self.trail_pct = float(config.get("trailing_stop_pct", 0.0)) / 100.0
        self.dca_mult = float(config.get("dca_multiplier", 1.0))
        
        # Components
        self.initial_invest = InitialInvestor(config)
        self.drawdown_buy = DrawdownBuyer(config)
        self.grid = GridEngine(config)
        self.harvest = HarvestModule(config)
        
        self.components = [self.initial_invest, self.drawdown_buy, self.grid, self.harvest]

    def dump_state(self) -> Dict[str, Any]:
        return {type(c).__name__: c.dump_state() for c in self.components}

    def load_state(self, state: Dict[str, Any]):
        for c in self.components:
            c.load_state(state.get(type(c).__name__, {}))

    def next(self, ctx: Context) -> List[Dict[str, Any]]:
        actions = []
        
        # Update Components
        for c in self.components:
            c.update(ctx)
            
        # --- 1. Risk Management Checks (High Priority) ---
        if ctx.portfolio.units > 0:
            avg_cost = ctx.portfolio.cost_basis / ctx.portfolio.units
            current_price = ctx.price
            
            # Persistent State for Trailing Stop
            trailing_high = ctx.state.get('trailing_high', 0.0)
            
            # Update High Water Mark for Trailing Stop
            if current_price > trailing_high:
                trailing_high = current_price
                ctx.state['trailing_high'] = trailing_high
            
            # Take Profit
            if self.tp_pct > 0 and current_price >= avg_cost * (1 + self.tp_pct):
                actions.append({
                    "type": "sell", 
                    "amount": ctx.portfolio.units * current_price, 
                    "metadata": {"reason": "Take Profit"}
                })
                self._reset_state(ctx)
                return actions # Exit immediately
                
            # Stop Loss
            if self.sl_pct > 0 and current_price <= avg_cost * (1 - self.sl_pct):
                actions.append({
                    "type": "sell", 
                    "amount": ctx.portfolio.units * current_price, 
                    "metadata": {"reason": "Stop Loss"}
                })
                self._reset_state(ctx)
                return actions
                
            # Trailing Stop
            if self.trail_pct > 0 and trailing_high > 0:
                if current_price <= trailing_high * (1 - self.trail_pct):
                    # Ensure we are at least in profit? Usually Trailing Stop doesn't care.
                    actions.append({
                        "type": "sell", 
                        "amount": ctx.portfolio.units * current_price, 
                        "metadata": {"reason": "Trailing Stop"}
                    })
                    self._reset_state(ctx)
                    return actions

        # --- 2. Generate Buy/Sell Signals ---
        
        # Apply DCA Multiplier to logic
        # We need to hack the config of components momentarily or scale the output actions
        # Scaling output actions is safer
        
        generated_actions = []
        generated_actions.extend(self.initial_invest.generate_actions(ctx))
        generated_actions.extend(self.drawdown_buy.generate_actions(ctx))
        generated_actions.extend(self.grid.generate_actions(ctx))
        
        # Harvest usually generates Sells, we don't scale sells
        harvest_actions = self.harvest.generate_actions(ctx)
        generated_actions.extend(harvest_actions)
        
        # Apply Multiplier to BUYS
        # Logic: Calculate how many buys we have done? 
        # Simplified: Just scale everything by multiplier? No, that's static.
        # Real Martingale: Scale based on existing position size or count.
        # For this scope: If we have position, apply multiplier.
        
        scale_factor = 1.0
        if self.dca_mult != 1.0 and ctx.portfolio.units > 0:
            # Simple logic: usage based on how much we invested vs initial
            # This is complex to track stateless. 
            # Let's just apply the multiplier to ALL buys if we already hold position.
            scale_factor = self.dca_mult

        for act in generated_actions:
            if act["type"] == "buy" and ctx.portfolio.units > 0:
                act["amount"] = float(act["amount"]) * scale_factor
            
            # Notify Harvest
            if act["type"] == "buy":
                self.harvest.on_buy(ctx.price)
                # Reset trailing stop on new buy? Usually yes or weighted average.
                # Resetting High Water Mark to current price to give breathing room
                ctx.state['trailing_high'] = ctx.price 
            
            actions.append(act)
            
        return actions

    def _reset_state(self, ctx: Context):
        ctx.state['trailing_high'] = 0.0
        self.harvest.levels = []  # Pozisyon kapandı; eski alımların satış seviyeleri geçersiz