import json
from datetime import datetime
from app.database import get_db_connection, get_write_connection

# --- Moved Functions from database.py ---

def save_session_state(session_id, state_dict, current_capital=None, holdings_dict=None, last_heartbeat=None):
    """Updates session state safely using IMMEDIATE transaction."""
    with get_write_connection() as conn:
        update_fields = ["state_json = ?"]
        params = [json.dumps(state_dict)]
        
        if current_capital is not None:
            update_fields.append("current_capital = ?")
            params.append(current_capital)
            
        if holdings_dict is not None:
            update_fields.append("holdings_json = ?")
            params.append(json.dumps(holdings_dict))
            
        if last_heartbeat:
            update_fields.append("last_heartbeat = ?")
            params.append(last_heartbeat)
        else:
            update_fields.append("last_updated = ?")
            params.append(datetime.utcnow())
            
        params.append(session_id)
        
        query = f"UPDATE sessions SET {', '.join(update_fields)} WHERE id = ?"
        conn.execute(query, params)

def log_event(session_id, message, level="INFO"):
    """Logs a system event."""
    try:
        with get_db_connection(commit=True) as conn:
            conn.execute("INSERT INTO logs (session_id, message, level, timestamp) VALUES (?, ?, ?, ?)", 
                         (session_id, message, level, datetime.utcnow()))
    except Exception as e:
        print(f"Log Error: {e}")

def record_trade(session_id, type, ticker, price, amount, timestamp=None):
    """Records a trade execution."""
    if timestamp is None:
        timestamp = datetime.utcnow()
    
    if isinstance(timestamp, datetime):
        timestamp = timestamp.isoformat()
        
    with get_write_connection() as conn:
        conn.execute("INSERT INTO trades (session_id, type, ticker, price, amount, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
                       (session_id, type, ticker, price, amount, timestamp))

def record_snapshot(session_id, date, equity, cash, holdings_value, drawdown=0, realized_pnl=0, unrealized_pnl=0, net_deposits=0):
    """Records a portfolio snapshot for charting."""
    with get_write_connection() as conn:
        conn.execute(
            """INSERT INTO snapshots (
                session_id, date, equity, cash, holdings_value, 
                drawdown, realized_pnl, unrealized_pnl, net_deposits
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (session_id, date, equity, cash, holdings_value, drawdown, realized_pnl, unrealized_pnl, net_deposits)
        )

def save_backtest_result(result_id, config, metrics):
    """Saves backtest results for config transfer."""
    strategy_name_for_db = config.get("custom_name") or config.get("strategy_name") or config.get("_strategy") or "Unknown"
    ticker_for_db = config.get("ticker", "Unknown")
    
    with get_write_connection() as conn:
        cursor = conn.cursor()
        # Check if exists (upsert)
        cursor.execute("SELECT id FROM backtest_history WHERE id = ?", (result_id,))
        if cursor.fetchone():
            cursor.execute('''
                UPDATE backtest_history 
                SET strategy_name = ?, ticker = ?, config_json = ?, metrics_json = ?, timestamp = ?
                WHERE id = ?
            ''', (
                strategy_name_for_db,
                ticker_for_db,
                json.dumps(config),
                json.dumps(metrics),
                datetime.utcnow(),
                result_id
            ))
        else:
            cursor.execute('''
                INSERT INTO backtest_history (id, strategy_name, ticker, config_json, metrics_json)
                VALUES (?, ?, ?, ?, ?)
            ''', (
                result_id,
                strategy_name_for_db,
                ticker_for_db,
                json.dumps(config),
                json.dumps(metrics)
            ))

def get_recent_backtests(limit=10):
    """Retrieves recent backtests."""
    with get_db_connection() as conn:
        rows = conn.execute("""
            SELECT * FROM backtest_history 
            WHERE strategy_name != 'Unknown' 
            AND strategy_name != 'Universal Strategy'
            AND strategy_name IS NOT NULL
            ORDER BY timestamp DESC 
            LIMIT ?
        """, (limit,)).fetchall()
        return [dict(row) for row in rows]

# --- New Functions for Lockdown Refactoring ---

def get_session_config(session_id):
    """Fetches config and strategy name for a session."""
    with get_db_connection() as conn:
        row = conn.execute("SELECT config_json, strategy_name FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return row

def get_session_state(session_id):
    """Fetches full session state."""
    with get_db_connection() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return row

def get_all_session_ids():
    """Fetches all session IDs."""
    with get_db_connection() as conn:
        rows = conn.execute("SELECT id FROM sessions").fetchall()
    return [row['id'] for row in rows]

def get_active_sessions_summary():
    """Fetches summary data for all active sessions."""
    with get_db_connection() as conn:
        rows = conn.execute("SELECT id, state_json, config_json, current_capital, holdings_json FROM sessions WHERE status = 'active'").fetchall()
    return rows

def get_active_strategies_details():
    """Fetches details for active strategies."""
    with get_db_connection() as conn:
        rows = conn.execute("SELECT id, strategy_name, current_capital, holdings_json, state_json, last_heartbeat FROM sessions WHERE status = 'active'").fetchall()
    return rows

def get_all_sessions_ordered():
    """Fetches all sessions ordered by creation date."""
    with get_db_connection() as conn:
        rows = conn.execute("SELECT * FROM sessions ORDER BY created_at DESC").fetchall()
    return rows

def get_backtest_by_id(result_id):
    """Fetches a backtest result by ID."""
    with get_db_connection() as conn:
        row = conn.execute("SELECT * FROM backtest_history WHERE id = ?", (result_id,)).fetchone()
    return row

def create_session(session_id, strategy_name, config, initial_capital):
    """Creates a new session."""
    with get_write_connection() as conn:
        conn.execute("""
            INSERT INTO sessions (id, strategy_name, config_json, state_json, holdings_json, current_capital, created_at, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'active')
        """, (session_id, strategy_name, json.dumps(config), json.dumps({}), json.dumps({}), initial_capital, datetime.utcnow().isoformat()))

def get_global_snapshots():
    """Fetches snapshots for all active sessions."""
    with get_db_connection() as conn:
        rows = conn.execute("""
            SELECT s.session_id, s.date, s.equity, s.net_deposits
            FROM snapshots s
            JOIN sessions sess ON s.session_id = sess.id
            WHERE sess.status = 'active'
            ORDER BY s.date ASC
        """).fetchall()
    return rows

def get_recent_logs(limit=50):
    """Fetches recent global logs."""
    with get_db_connection() as conn:
        rows = conn.execute("SELECT * FROM logs ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
    return rows

def get_session_snapshots(session_id):
    """Fetches snapshots for a specific session."""
    with get_db_connection() as conn:
        rows = conn.execute("SELECT * FROM snapshots WHERE session_id = ? ORDER BY date ASC", (session_id,)).fetchall()
    return rows

def get_session_trades(session_id):
    """Fetches trades for a specific session."""
    with get_db_connection() as conn:
        rows = conn.execute("SELECT * FROM trades WHERE session_id = ? ORDER BY timestamp DESC", (session_id,)).fetchall()
    return rows

def get_session_logs(session_id, limit=100):
    """Fetches logs for a specific session."""
    with get_db_connection() as conn:
        rows = conn.execute("SELECT * FROM logs WHERE session_id = ? ORDER BY timestamp DESC LIMIT ?", (session_id, limit)).fetchall()
    return rows

def update_session_balance(session_id, new_capital, state_json):
    """Updates session balance and state."""
    with get_write_connection() as conn:
        conn.execute("UPDATE sessions SET current_capital = ?, state_json = ? WHERE id = ?", (new_capital, state_json, session_id))

def delete_session(session_id):
    """Deletes a session and all related data."""
    with get_write_connection() as conn:
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        conn.execute("DELETE FROM snapshots WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM trades WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM logs WHERE session_id = ?", (session_id,))

def bulk_insert_snapshots(data):
    """Bulk inserts snapshots."""
    with get_db_connection(commit=True) as conn:
        conn.executemany(
            """INSERT INTO snapshots (
                session_id, date, equity, cash, holdings_value, 
                drawdown, realized_pnl, unrealized_pnl, net_deposits
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            data
        )

def delete_backtest_by_id(result_id):
    """Deletes a single backtest result."""
    with get_write_connection() as conn:
        conn.execute("DELETE FROM backtest_history WHERE id = ?", (result_id,))

def delete_backtest_history_by_name(custom_name):
    """Deletes backtest history by custom name."""
    with get_write_connection() as conn:
        conn.execute("DELETE FROM backtest_history WHERE json_extract(config_json, '$.custom_name') = ?", (custom_name,))
