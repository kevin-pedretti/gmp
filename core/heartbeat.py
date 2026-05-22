import time
import os
import sys
import glob

_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from log_service import get_logger

BASE = os.path.dirname(_DIR)  # project root
log = get_logger("heartbeat", console=True)


def get_progress():
    files = [f for f in glob.glob(f"{BASE}/**/*", recursive=True) if os.path.isfile(f)]
    total_lines = 0
    for f in files:
        try:
            with open(f) as fh:
                total_lines += sum(1 for _ in fh)
        except Exception:
            pass
    return len(files), total_lines


def heartbeat():
    log.info("heartbeat started — reporting every hour")
    while True:
        file_count, line_count = get_progress()
        log.info("Hello from gmp!")
        log.info("Progress: %d file(s), %d line(s) of code", file_count, line_count)
        time.sleep(3600)

if __name__ == "__main__":
    heartbeat()
