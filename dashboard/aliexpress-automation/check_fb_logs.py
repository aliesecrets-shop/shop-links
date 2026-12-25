import requests
try:
    logs = requests.get('http://localhost:8000/api/live-logs?limit=100').json()
    for log in reversed(logs):
        if 'facebook' in log.get('message', '').lower() or 'fb' in log.get('module', '').lower() or log.get('level') == 'ERROR':
            time_val = log.get('timestamp', log.get('time', 'Unknown Time'))
            msg = f"[{time_val}] {log.get('level')}: {log.get('message')}"
            print(msg.encode('ascii', 'replace').decode('ascii'))
except Exception as e:
    print('Failed to get logs:', e)
