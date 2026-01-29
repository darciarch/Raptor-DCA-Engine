import os
import json
import uuid
import datetime
import pandas as pd
import yfinance as yf
from typing import Dict, Any

from app.core import Engine
from app.market_data import prepare_market_data, MarketDataFetcher
from app.visualizer import Visualizer
from app.metrics import calculate_metrics
from app.monte_carlo import MonteCarlo
from app.strategy_loader import load_strategy_class
from app.repository import save_backtest_result, delete_backtest_history_by_name

def run_backtest_service(
    strategy_name: str,
    custom_name: str,
    ticker: str,
    mc_runs: int,
    params: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Orchestrates the backtest execution:
    1. Loads Strategy
    2. Fetches Data
    3. Runs Engine
    4. Runs Monte Carlo
    5. Generates Report
    6. Saves to DB
    """
    
    # 1. Load Strategy
    StrategyClass = load_strategy_class(strategy_name)
    if not StrategyClass:
        raise ValueError(f"Could not load strategy {strategy_name}")

    # 2. Download Data
    print(f"Downloading data for {ticker}...")
    try:
        # auto_adjust=True to silence warnings and get adjusted data
        df = yf.download(ticker, period="5y", interval="1d", progress=False, auto_adjust=True)
        if df.empty: raise ValueError(f"No data found for {ticker}")
        
        if isinstance(df.columns, pd.MultiIndex): df.columns = df.columns.get_level_values(0)
        df = df.reset_index()
        df.columns = [c.lower() for c in df.columns]
        
        if "date" not in df.columns and "index" in df.columns: df = df.rename(columns={"index": "date"})
        if "close" not in df.columns and "adj close" in df.columns: df["close"] = df["adj close"]
            
        df["date"] = pd.to_datetime(df["date"])
        df = df.sort_values("date")
    except Exception as e:
        raise RuntimeError(f"Error downloading data: {e}")

    # 3. Parse Params (Type Conversion)
    cfg = {}
    params_def = StrategyClass.get_parameters()
    
    for p in params_def:
        name = p["name"]
        val = params.get(name)
        
        if p["type"] == "boolean":
            if val: cfg[name] = (str(val).lower() == "true")
            else: cfg[name] = p["default"]
        elif val is not None:
            if p["type"] == "number":
                try:
                    if "." in str(val): cfg[name] = float(val)
                    else: cfg[name] = int(val)
                except: cfg[name] = p["default"]
            else:
                cfg[name] = val
        else:
             cfg[name] = p["default"]

    # Merge other params that might not be in definition but passed (like initial_invest_total)
    for k, v in params.items():
        if k not in cfg:
            cfg[k] = v

    cfg["ticker"] = ticker
    cfg.setdefault("allow_negative_cash", True)
    cfg["strategy_name"] = custom_name
    cfg["custom_name"] = custom_name
    cfg["_base_strategy"] = strategy_name
    
    # 4. Prepare Market Data
    fx = pd.DataFrame({"date": df["date"], "usdtry": 1.0})
    market_data = prepare_market_data(df, fx, start_date=df["date"].min(), end_date=df["date"].max())

    # 5. Run Backtest
    print(f"Running backtest for {strategy_name}...")
    strategy = StrategyClass(cfg)
    engine = Engine(strategy, cash=float(cfg.get("initial_invest_total", 10000.0)), bond_yield_pa=0.02)
    results = engine.run(market_data)
    metrics = calculate_metrics(results)
    print("Backtest complete.")
    
    # 6. Run Monte Carlo
    mc_results = None
    if mc_runs > 0:
        print(f"Running {mc_runs} Monte Carlo simulations...")
        sim = MonteCarlo(StrategyClass, cfg, market_data)
        mc_results = sim.run(n_simulations=mc_runs)
        
    # 7. Generate Report Data
    final_value = results["portfolio"].iloc[-1]
    stats = {
        "final_value": final_value,
        "cagr_vs_contrib": (final_value / engine.portfolio.total_contributed) ** (1 / (len(results)/252)) - 1 if engine.portfolio.total_contributed > 0 else 0
    }
    
    # Standardize Metrics for DB
    db_metrics = {
        "final_value": final_value,
        "cagr": stats.get("cagr_vs_contrib", 0) * 100,
        "max_dd": metrics.get("Max Drawdown", 0) * 100 if isinstance(metrics, dict) else 0
    }
    
    viz = Visualizer(results, stats, metrics)
    display_title = custom_name if custom_name else f"Backtest: {strategy_name}"
    components = viz.get_report_components(title=display_title, mc_results=mc_results)
    
    # 8. Save Result to DB
    result_id = str(uuid.uuid4())
    
    try:
        # Prune Old Runs
        # Prune Old Runs
        delete_backtest_history_by_name(custom_name)
        
        # Auto-Save Config
        # Assuming we are running from project root
        config_dir = os.path.join(os.getcwd(), "configs") 
        if not os.path.exists(config_dir): os.makedirs(config_dir)
        with open(os.path.join(config_dir, f"{custom_name}.json"), "w") as f:
            json.dump(cfg, f, indent=4)

        # Save to SQLite
        save_backtest_result(result_id, cfg, db_metrics)
        
        # Save to JSON History (Legacy)
        history_dir = os.path.join(os.getcwd(), "results")
        if not os.path.exists(history_dir): os.makedirs(history_dir)
        history_file = os.path.join(history_dir, "history.json")
        
        history = []
        if os.path.exists(history_file):
            with open(history_file, "r") as f:
                try: history = json.load(f)
                except: history = []

        history = [h for h in history if h.get('custom_name') != custom_name]

        record = {
            "id": result_id,
            "timestamp": datetime.datetime.now().isoformat(),
            "strategy_name": strategy_name,
            "custom_name": custom_name or strategy_name,
            "ticker": ticker,
            "metrics": db_metrics,
            "config": cfg
        }
        history.append(record)
        with open(history_file, "w") as f: json.dump(history, f, indent=4)
            
    except Exception as e:
        print(f"Error saving history: {e}")

    # 9. Return Context
    return {
        "title": display_title,
        "metrics_table": components["metrics_table"],
        "mc_table": components["mc_table"],
        "plot_json": components["plot_json"],
        "plot_portfolio_json": components["plot_portfolio_json"],
        "plot_drawdown_json": components["plot_drawdown_json"],
        "plot_returns_json": components["plot_returns_json"],
        "json_data": components["json_data"],
        "mc_runs": mc_runs,
        "config": cfg,
        "result_id": result_id
    }
