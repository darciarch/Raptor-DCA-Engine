# -*- coding: utf-8 -*-
from flask import Flask, render_template, request, redirect, url_for, jsonify
import os
import json
import webbrowser
from threading import Lock, Timer

# Import Service
from app.services.backtest_service import run_backtest_service, config_path, update_history_file, CONFIG_DIR

# Import Strategy Loader (still needed for params API)
from app.strategy_loader import list_strategies, load_strategy_class

# Import Lockdown & DB
from app.database import init_db, get_db_connection
from app.lockdown import lockdown_manager, _to_iso_utc
from app.repository import get_recent_backtests

app = Flask(__name__, template_folder="../templates", static_folder="../static")
LAST_CONTEXT = {}
REPORT_LOCK = Lock()

# Geçmiş boşken ana sayfada açılan strateji (configs/ klasöründeki dosyanın adı)
EXAMPLE_STRATEGY = "BTC DCA Example"

# Initialize DB and Scheduler
init_db()
lockdown_manager.start()

# --- Routes ---
# Uygulamanın ana sayfası rapordur
@app.route("/")
def index():
    return redirect(url_for("report_get"))

# Yeni strateji oluşturma, kayıtlı strateji yükleme ve ayar düzenleme sayfası
@app.route("/start")
def start_page(report_error=None):
    strategies = list_strategies()
    return render_template("index.html", strategies=strategies, report_error=report_error)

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

def _run_config(cfg):
    """Kayıtlı ayarlarla backtest çalıştırır ve raporu günceller."""
    global LAST_CONTEXT
    LAST_CONTEXT = run_backtest_service(
        cfg.get("_strategy"), cfg.get("custom_name"), cfg.get("ticker"), int(cfg.get("mc_runs", 50)), cfg
    )

def _home_config():
    """Ana sayfada açılacak ayarlar: son çalıştırılan strateji, yoksa örnek strateji."""
    recent = get_recent_backtests(limit=1)
    if recent: return json.loads(recent[0]["config_json"])

    example_file = config_path(EXAMPLE_STRATEGY)
    if not os.path.exists(example_file): return None
    with open(example_file, "r") as f: return json.load(f)

@app.route("/fullscreen")
def fullscreen():
    global LAST_CONTEXT
    if not LAST_CONTEXT: return redirect(url_for('report_get'))
    mode = request.args.get('mode', 'all')
    return render_template("fullscreen.html", mode=mode, **LAST_CONTEXT)

@app.route("/report")
def report_get():
    # Kilit, sayfa iki sekmede birden açılırsa backtest'in iki kez çalışmasını önler
    with REPORT_LOCK:
        if not LAST_CONTEXT:
            try:
                cfg = _home_config()
                if not cfg: return redirect(url_for("start_page"))
                _run_config(cfg)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return start_page(report_error=str(e)), 503
    return render_template("report.html", **LAST_CONTEXT)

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
    
    try: filepath = config_path(name)
    except ValueError as e: return jsonify({"error": str(e)}), 400
    
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(filepath, "w") as f:
        json.dump(config, f, indent=4)
    return jsonify({"success": True})

@app.route("/config/load/<name>")
def load_config(name):
    try: filepath = config_path(name)
    except ValueError as e: return jsonify({"error": str(e)}), 400
    if not os.path.exists(filepath): return jsonify({"error": "Config not found"}), 404
        
    with open(filepath, "r") as f: config = json.load(f)
    return jsonify(config)

@app.route("/config/list")
def list_configs():
    if not os.path.exists(CONFIG_DIR): return jsonify({"configs": []})
    configs = [f[:-5] for f in os.listdir(CONFIG_DIR) if f.endswith(".json")]
    return jsonify({"configs": configs})

@app.route("/api/delete_strategy", methods=["POST"])
def delete_strategy():
    try:
        data = request.json
        name = data.get("name")
        if not name: return jsonify({"error": "Name required"}), 400
        
        # 1. Delete Config File
        config_file = config_path(name)
        if os.path.exists(config_file):
            os.remove(config_file)
            
        # 2. Delete from DB
        with get_db_connection(commit=True) as conn:
            conn.execute("DELETE FROM backtest_history WHERE json_extract(config_json, '$.custom_name') = ?", (name,))
        update_history_file(name)
        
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
                rec['timestamp'] = _to_iso_utc(rec['timestamp'])
                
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
    
    # Run Service directly
    try:
        _run_config(json.loads(row['config_json']))
        # Bu çalıştırma eski kaydın yerine geçti; sayfa yenilenince rapor yine açılsın
        return redirect(url_for("report_get"))
    except Exception as e:
        return f"Error re-running history: {str(e)}", 500

# --- Register Lockdown Blueprint ---
from app.lockdown_routes import lockdown_bp
app.register_blueprint(lockdown_bp)

def open_browser():
    webbrowser.open_new("http://127.0.0.1:5000/report")

if __name__ == "__main__":
    Timer(1, open_browser).start()
    app.run(port=5000, debug=False)
