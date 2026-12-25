import requests
import time
import sys

print("Triggering Test Facebook Post...")
try:
    r = requests.post('http://localhost:8000/api/test-post/facebook')
    print("Response:", r.json())
except Exception as e:
    print("Failed to trigger:", e)
    sys.exit(1)

seen_logs = set()
for _ in range(15):
    try:
        logs = requests.get('http://localhost:8000/api/live-logs?limit=30').json()
        for log in reversed(logs):
            msg = log.get('message', '')
            if getattr(log, 'level', '') == 'ERROR' or 'fb' in log.get('module', '').lower() or 'facebook' in msg.lower() or 'post' in msg.lower():
                time_val = log.get('timestamp', log.get('time', ''))
                line = f"[{time_val}] {log.get('level')} {log.get('module')}: {msg}"
                if line not in seen_logs:
                    print(line.encode('ascii', 'replace').decode('ascii'))
                    seen_logs.add(line)
        
        # break if finished
        if any("Facebook multi-post attempt completed" in l.get('message', '') for l in logs):
            break
    except Exception as e:
        print("Log error:", e)
    time.sleep(5)
