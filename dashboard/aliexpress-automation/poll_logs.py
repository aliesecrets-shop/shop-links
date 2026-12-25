import requests
import time
import sys

# keep track of seen messages to avoid spam
seen = set()

for _ in range(30): # 2.5 minutes max
    try:
        logs = requests.get('http://localhost:8000/api/live-logs?limit=50').json()
        for log in reversed(logs):
            msg = f"[{log['time']}] {log['level']}: {log['message']}"
            if msg not in seen:
                print(msg)
                seen.add(msg)
            
            if "Cycle complete" in log['message'] or "Automation cycle completed" in log['message']:
                print("--- CYCLE FINISHED ---")
                sys.exit(0)
    except Exception as e:
        print("Error pulling logs:", e)
    
    time.sleep(5)
