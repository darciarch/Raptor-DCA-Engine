def calculate_holdings_value(holdings, price, ticker):
    """Calculates the total value of holdings for a given ticker."""
    units = holdings.get(ticker, 0.0)
    return units * price

def calculate_equity(current_capital, holdings_value):
    """Calculates total equity."""
    return current_capital + holdings_value

def calculate_drawdown(max_equity, current_equity):
    """Calculates drawdown percentage."""
    if max_equity > 0:
        return (max_equity - current_equity) / max_equity
    return 0.0

def calculate_max_drawdown(current_drawdown, max_drawdown_so_far):
    """Updates max drawdown."""
    return max(current_drawdown, max_drawdown_so_far)

def calculate_unrealized_pnl(holdings_value, cost_basis):
    """Calculates unrealized PnL."""
    return holdings_value - cost_basis

def calculate_net_pnl(equity, net_deposits):
    """Calculates net PnL."""
    return equity - net_deposits

def calculate_net_pnl_pct(equity, net_deposits):
    """Calculates net PnL percentage."""
    if net_deposits > 0:
        return (equity - net_deposits) / net_deposits
    return 0.0

def calculate_max_runup(max_equity, net_deposits, initial_capital):
    """Calculates max run-up percentage."""
    denominator = max(net_deposits, initial_capital)
    if denominator > 0:
        return max(0.0, (max_equity - net_deposits) / denominator)
    return 0.0

def calculate_trade_units(amount_usd, price):
    """Calculates number of units to buy/sell."""
    if price == 0: return 0
    return amount_usd / price

def calculate_sell_revenue(units, price):
    """Calculates revenue from selling units."""
    return units * price

def calculate_basis_reduction(cost_basis, pct_sold):
    """Calculates how much to reduce cost basis by."""
    return cost_basis * pct_sold

def calculate_realized_pnl_change(revenue, basis_reduction):
    """Calculates the change in realized PnL for a trade."""
    return revenue - basis_reduction
