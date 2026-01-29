import sys
import os

# Add current directory to path
sys.path.append(os.getcwd())

try:
    print("Importing app.database...")
    import app.database
    print("Importing app.repository...")
    import app.repository
    print("Importing app.lockdown...")
    import app.lockdown
    print("Importing app.market_data...")
    import app.market_data
    print("Importing app.services.backtest_service...")
    import app.services.backtest_service
    
    print("All imports successful!")
except Exception as e:
    print(f"Import failed: {e}")
    sys.exit(1)
