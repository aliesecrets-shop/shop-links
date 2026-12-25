"""Run the autopilot: `python -m autopilot` (dashboard on http://127.0.0.1:8000, local only)."""

import os

import uvicorn

from .app import PORT, app

if __name__ == "__main__":
    print(f"Ali Secrets Autopilot: http://127.0.0.1:{PORT}  (local only; mode defaults to dry-run)")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
