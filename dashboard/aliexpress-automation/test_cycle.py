import logging
from automation_engine import run_automation_cycle

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

print("Starting manual debug cycle...")
run_automation_cycle()
print("Cycle completed.")
