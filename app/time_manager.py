import sqlite3
import os
from datetime import datetime, timedelta
from .database import get_db_connection

# Global cache for offset to avoid DB hits on every call
_TIME_OFFSET_SECONDS = 0
_OFFSET_INITIALIZED = False

def _load_offset():
    global _TIME_OFFSET_SECONDS, _OFFSET_INITIALIZED
    try:
        with get_db_connection() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = 'time_offset_seconds'").fetchone()
        
        if row and row['value']:
            _TIME_OFFSET_SECONDS = float(row['value'])
        else:
            _TIME_OFFSET_SECONDS = 0
    except Exception as e:
        print(f"Error loading time offset: {e}")
        _TIME_OFFSET_SECONDS = 0
    _OFFSET_INITIALIZED = True

def get_corrected_now():
    """Returns the current UTC time corrected by the manual offset."""
    if not _OFFSET_INITIALIZED:
        _load_offset()
    
    # System UTC + Offset = Corrected Real Time
    return datetime.utcnow() + timedelta(seconds=_TIME_OFFSET_SECONDS)

def set_manual_time(manual_time_iso):
    """
    Sets the offset based on the difference between the provided manual time 
    and the current system time.
    """
    global _TIME_OFFSET_SECONDS
    
    try:
        # Safety Check for Production
        if os.environ.get('LOCKDOWN_ENV') == 'PROD':
            return False, "Manual time disabled in PROD environment"

        # Parse manual time (assume UTC if no timezone info, or convert to UTC)
        # Frontend should send ISO string
        if manual_time_iso.endswith('Z'):
            manual_dt = datetime.fromisoformat(manual_time_iso.replace('Z', ''))
        else:
            manual_dt = datetime.fromisoformat(manual_time_iso)
            
        system_now = datetime.utcnow()
        
        # Offset = Manual - System
        # Example: System=Dec 4, Manual=Nov 24. Offset = -10 days.
        # Corrected = System + (-10 days) = Nov 24.
        offset = (manual_dt - system_now).total_seconds()
        
        with get_db_connection(commit=True) as conn:
            conn.execute(
                "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                ('time_offset_seconds', str(offset), datetime.utcnow())
            )
        
        _TIME_OFFSET_SECONDS = offset
        return True, offset
    except Exception as e:
        print(f"Error setting manual time: {e}")
        return False, str(e)

def get_time_offset():
    if not _OFFSET_INITIALIZED:
        _load_offset()
    return _TIME_OFFSET_SECONDS
