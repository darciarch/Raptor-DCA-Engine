import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.database import init_db, DB_PATH

print(f"Initializing DB at: {DB_PATH}")
init_db()
print("Done.")
