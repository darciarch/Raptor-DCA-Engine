# -*- coding: utf-8 -*-
from flask import Flask, render_template, request, redirect, url_for, jsonify
import os
import json
import webbrowser
from threading import Timer

# Import Service
from app.services.backtest_service import run_backtest_service

# Import Strategy Loader (still needed for params API)
from app.strategy_loader import list_strategies, load_strategy_class

# Import Lockdown & DB
from app.database import init_db, get_db_connection
from app.lockdown import lockdown_manager

app = Flask(__name__, template_folder="../templates", static_folder="../static")
LAST_CONTEXT = {}

# Initialize DB and Scheduler
init_db()
lockdown_manager.start()

# --- Routes ---
@app.route("/")
def index():
    strategies = list_strategies()
    return render_template("index.html", strategies=strategies)

@app.route("/run", methods=["POST"])
def run_backtest():
    # Parse Request
    strategy_name = request.form.get("strategy")
    custom_name = request.form.get("custom_name")
    ticker = request.form.get("ticker")
    mc_runs = int(request.form.get("mc_runs", 50))
    
    # Collect all form params
    params = request.form.to_dict()
    
    # Run Service
    try:
        global LAST_CONTEXT
        LAST_CONTEXT = run_backtest_service(strategy_name, custom_name, ticker, mc_runs, params)
        return render_template("report.html", **LAST_CONTEXT)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"Error running backtest: {str(e)}", 500

@app.route("/fullscreen")
def fullscreen():
    global LAST_CONTEXT
    if not LAST_CONTEXT: return redirect(url_for('index'))
    mode = request.args.get('mode', 'all')
    return render_template("fullscreen.html", mode=mode, **LAST_CONTEXT)

@app.route("/report")
def report_get():
    global LAST_CONTEXT
    if not LAST_CONTEXT: return redirect(url_for('index'))
    return render_template("report.html", **LAST_CONTEXT)

@app.route("/report/available")
def report_available():
    return jsonify({"available": bool(LAST_CONTEXT)})

@app.route("/shutdown", methods=["POST"])
def shutdown():
    import os, signal
    os.kill(os.getpid(), signal.SIGINT)
    return "Server shutting down..."

# --- Configuration API ---
@app.route("/strategy_params/<strategy_name>")
def get_strategy_params(strategy_name):
    StrategyClass = load_strategy_class(strategy_name)
    if not StrategyClass: return jsonify({"error": "Strategy not found"}), 404
    return jsonify({"params": StrategyClass.get_parameters()})

@app.route("/config/save", methods=["POST"])
def save_config():
    data = request.json
    name = data.get("name")
    config = data.get("config")
    if not name or not config: return jsonify({"error": "Missing name or config"}), 400
    
    config_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "configs")
    if not os.path.exists(config_dir): os.makedirs(config_dir)
    
    with open(os.path.join(config_dir, f"{name}.json"), "w") as f:
        json.dump(config, f, indent=4)
    return jsonify({"success": True})

@app.route("/config/load/<name>")
def load_config(name):
    config_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "configs")
    filepath = os.path.join(config_dir, f"{name}.json")
    if not os.path.exists(filepath): return jsonify({"error": "Config not found"}), 404
        
    with open(filepath, "r") as f: config = json.load(f)
    return jsonify(config)

@app.route("/config/list")
def list_configs():
    config_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "configs")
    if not os.path.exists(config_dir): return jsonify({"configs": []})
    configs = [f[:-5] for f in os.listdir(config_dir) if f.endswith(".json")]
    return jsonify({"configs": configs})

@app.route("/api/delete_strategy", methods=["POST"])
def delete_strategy():
    try:
        data = request.json
        name = data.get("name")
        if not name: return jsonify({"error": "Name required"}), 400
        
        # 1. Delete Config File
        config_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "configs")
        config_file = os.path.join(config_dir, f"{name}.json")
        if os.path.exists(config_file):
            os.remove(config_file)
            
        # 2. Delete from DB
        with get_db_connection(commit=True) as conn:
            conn.execute("DELETE FROM backtest_history WHERE json_extract(config_json, '$.custom_name') = ?", (name,))
        
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# --- Leaderboard & History Helpers ---
def _build_history(dedup=True, mode="latest"):
    try:
        with get_db_connection() as conn:
            rows = conn.execute("SELECT * FROM backtest_history ORDER BY timestamp DESC").fetchall()
        
        history = []
        for row in rows:
            try:
                rec = dict(row)
                rec['config'] = json.loads(rec['config_json'])
                try:
                    rec['metrics'] = json.loads(rec['metrics_json'])
                except Exception:
                    rec['metrics'] = {}
                
                # FILTER: Only show named strategies
                if not rec['config'].get('custom_name'):
                    continue
                    
                rec['custom_name'] = rec['config'].get('custom_name') or rec.get('strategy_name') or rec['config'].get('_strategy')
                
                # Backfill Metrics for legacy records
                metrics = rec['metrics'] if isinstance(rec['metrics'], dict) else {}
                if 'cagr' not in metrics and 'cagr_vs_contrib' in metrics:
                    try: metrics['cagr'] = float(metrics['cagr_vs_contrib']) * 100
                    except: metrics['cagr'] = 0
                if 'max_dd' not in metrics and 'Max Drawdown' in metrics:
                    try: metrics['max_dd'] = float(metrics['Max Drawdown']) * 100
                    except: metrics['max_dd'] = 0
                metrics.setdefault('cagr', 0)
                metrics.setdefault('max_dd', 0)
                rec['metrics'] = metrics
                
                history.append(rec)
            except: continue

        if not dedup:
            return history

        # Deduplicate by Custom Name (Strict Override)
        best_runs = {}
        for entry in history:
            name = entry['custom_name']
            if name not in best_runs:
                best_runs[name] = entry
            else:
                if mode == "best_cagr":
                    try: cagr = float(entry['metrics'].get('cagr', 0))
                    except: cagr = 0
                    try: best_cagr = float(best_runs[name]['metrics'].get('cagr', 0))
                    except: best_cagr = 0
                    if cagr > best_cagr: best_runs[name] = entry
                
        deduplicated = list(best_runs.values())
        
        # Sort for display
        if mode == "latest":
            deduplicated.sort(key=lambda x: x.get("timestamp") or "", reverse=True)
        else:
            deduplicated.sort(key=lambda x: float(x["metrics"].get("cagr", 0) or 0), reverse=True)
            
        return deduplicated
    except Exception as e:
        return {"error": str(e)}

# --- Leaderboard & History ---
@app.route("/api/leaderboard")
def get_leaderboard():
    data = _build_history(dedup=True, mode="best_cagr")
    if isinstance(data, dict) and data.get("error"):
        return jsonify(data), 500
    return jsonify(data)

@app.route("/api/history")
def get_history():
    data = _build_history(dedup=True, mode="latest")
    if isinstance(data, dict) and data.get("error"):
        return jsonify(data), 500
    return jsonify(data)

@app.route("/run_history/<id>")
def run_history(id):
    with get_db_connection() as conn:
        row = conn.execute("SELECT * FROM backtest_history WHERE id = ?", (id,)).fetchone()
    
    if not row: return "History not found", 404
    
    cfg = json.loads(row['config_json'])
    strategy_name = row['strategy_name']
    custom_name = cfg.get('custom_name')
    ticker = cfg.get('ticker')
    
    # Run Service directly
    try:
        global LAST_CONTEXT
        LAST_CONTEXT = run_backtest_service(strategy_name, custom_name, ticker, 50, cfg)
        return render_template("report.html", **LAST_CONTEXT)
    except Exception as e:
        return f"Error re-running history: {str(e)}", 500

# --- Register Lockdown Blueprint ---
from app.lockdown_routes import lockdown_bp
app.register_blueprint(lockdown_bp)

def open_browser():
    webbrowser.open_new("http://127.0.0.1:5000")

if __name__ == "__main__":
    Timer(1, open_browser).start()
    app.run(port=5000, debug=False)
