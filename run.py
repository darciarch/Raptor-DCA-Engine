# -*- coding: utf-8 -*-
import sys
import os
import socket
import time
from threading import Timer

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app.web import app, open_browser

def is_port_in_use(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(('localhost', port)) == 0

def kill_process_on_port(port):
    try:
        # MacOS/Linux specific
        # Yalnızca portu dinleyen program; yoksa sayfası açık kalan tarayıcı da kapanır
        command = f"lsof -t -iTCP:{port} -sTCP:LISTEN"
        pids = os.popen(command).read().strip().split('\n')
        for pid in pids:
            if pid:
                print(f"Port {port} is in use by PID {pid}. Killing it...")
                try:
                    os.kill(int(pid), 9)
                except ProcessLookupError:
                    pass
        time.sleep(1) # Wait for release
        return not is_port_in_use(port)
    except Exception as e:
        print(f"Failed to kill process on port {port}: {e}")
    return False

if __name__ == "__main__":
    PORT = 5000
    
    print("Starting RaptorDCA Pro Web Interface...")
    
    if is_port_in_use(PORT):
        print(f"Port {PORT} is busy.")
        if kill_process_on_port(PORT):
            print(f"Freed port {PORT}.")
        else:
            print(f"Could not free port {PORT}. Trying {PORT+1}...")
            PORT += 1

    print(f"Running on http://127.0.0.1:{PORT}/report")
    
    # Update the browser open function to use the correct port
    def open_browser_correct_port():
        import webbrowser
        webbrowser.open_new(f"http://127.0.0.1:{PORT}/report")

    Timer(1.5, open_browser_correct_port).start()
    
    try:
        app.run(port=PORT, debug=False, threaded=True)
    except Exception as e:
        print(f"CRITICAL ERROR: {e}")
        input("Press Enter to exit...")
