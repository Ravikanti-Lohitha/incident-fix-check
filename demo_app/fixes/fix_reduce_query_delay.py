import re
import sys
from pathlib import Path

CONFIG_PATH = Path("demo_app/app/config.py")


def apply_fix() -> bool:
    text = CONFIG_PATH.read_text(encoding="utf-8")
    pattern = r"^QUERY_DELAY_SEC\s*=.*$"
    if not re.search(pattern, text, flags=re.MULTILINE):
        print("FIX FAILED: 'QUERY_DELAY_SEC' not found in demo_app/app/config.py")
        return False

    updated = re.sub(pattern, "QUERY_DELAY_SEC = 0.02", text, flags=re.MULTILINE)
    CONFIG_PATH.write_text(updated, encoding="utf-8")
    print("FIX APPLIED: Set QUERY_DELAY_SEC = 0.02 in demo_app/app/config.py")
    return True


if __name__ == "__main__":
    sys.exit(0 if apply_fix() else 1)