import sqlite3
import json
import os
import time
import threading
from datetime import datetime
from contextlib import contextmanager

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "db_data", "lockdown.db")

# Global Lock for extra safety in critical write sections (optional but good for 'Check-Then-Act')
WRITE_LOCK = threading.Lock()

@contextmanager
def get_db_connection(commit=False, isolation_level=None):
    """
    Context Manager for SQLite connection.
    Handles open/close, commit/rollback, and timeout automatically.
    """
    conn = sqlite3.connect(DB_PATH, timeout=20.0, check_same_thread=False, isolation_level=isolation_level)
    conn.row_factory = sqlite3.Row
    
    # Enable WAL mode for better concurrency (Readers don't block Writers)
    conn.execute("PRAGMA journal_mode=WAL;")
    
    try:
        yield conn
        if commit:
            conn.commit()
    except sqlite3.OperationalError as e:
        # Retry logic could be added here if needed, but timeout usually handles it
        print(f"DB Error: {e}")
        conn.rollback()
        raise e
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

@contextmanager
def get_write_connection():
    """
    Specialized connection for WRITE operations using IMMEDIATE transaction mode.
    This ensures that when the transaction starts, no other writers can interfere.
    """
    with get_db_connection(commit=True, isolation_level='IMMEDIATE') as conn:
        yield conn

def init_db():
    """Initializes the database tables."""
    with get_db_connection(commit=True) as conn:
        cursor = conn.cursor()
        
        # 1. Sessions Table (Active Strategies)
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            strategy_name TEXT NOT NULL,
            config_json TEXT NOT NULL,
            state_json TEXT,
            status TEXT DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_updated TIMESTAMP,
            last_heartbeat TIMESTAMP,
            initial_capital REAL,
            current_capital REAL,
            holdings_json TEXT
        )
        ''')
        
        # 2. Trades Table (Buy/Sell History)
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            type TEXT,
            ticker TEXT,
            price REAL,
            amount REAL,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (session_id) REFERENCES sessions (id)
        )
        ''')

        # 3. Snapshots Table (Time Series for Graphs)
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            date TIMESTAMP,
            equity REAL,
            cash REAL,
            holdings_value REAL,
            drawdown REAL DEFAULT 0,
            realized_pnl REAL DEFAULT 0,
            unrealized_pnl REAL DEFAULT 0,
            net_deposits REAL DEFAULT 0,
            FOREIGN KEY (session_id) REFERENCES sessions (id)
        )
        ''')
        
        # 4. Logs Table (System Logs)
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            level TEXT,
            message TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (session_id) REFERENCES sessions (id)
        )
        ''')
        
        # 5. Backtest History Table (For Config Transfer)
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS backtest_history (
            id TEXT PRIMARY KEY,
            strategy_name TEXT,
            ticker TEXT,
            config_json TEXT,
            metrics_json TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        
        # 6. Settings Table (Global Settings)
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        
        # --- MIGRATION LOGIC ---
        try:
            # Sessions: last_heartbeat
            cursor.execute("PRAGMA table_info(sessions)")
            columns = [info[1] for info in cursor.fetchall()]
            if 'last_heartbeat' not in columns:
                print("Migrating sessions: adding last_heartbeat")
                cursor.execute("ALTER TABLE sessions ADD COLUMN last_heartbeat TIMESTAMP")
                
            # Snapshots: drawdown, realized_pnl, unrealized_pnl, net_deposits
            cursor.execute("PRAGMA table_info(snapshots)")
            columns = [info[1] for info in cursor.fetchall()]
            new_cols = {
                'drawdown': 'REAL DEFAULT 0',
                'realized_pnl': 'REAL DEFAULT 0',
                'unrealized_pnl': 'REAL DEFAULT 0',
                'net_deposits': 'REAL DEFAULT 0'
            }
            for col, type_def in new_cols.items():
                if col not in columns:
                    print(f"Migrating snapshots: adding {col}")
                    cursor.execute(f"ALTER TABLE snapshots ADD COLUMN {col} {type_def}")
                    
        except Exception as e:
            print(f"Migration warning: {e}")
            
    print(f"Database initialized at {DB_PATH}")
