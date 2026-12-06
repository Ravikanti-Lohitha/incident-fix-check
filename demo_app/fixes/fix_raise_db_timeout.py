import re
import sys
from pathlib import Path

CONFIG_PATH = Path("demo_app/app/config.py")


def apply_fix() -> bool:
    text = CONFIG_PATH.read_text(encoding="utf-8")
    pattern = r"^DB_TIMEOUT\s*=.*$"
    if not re.search(pattern, text, flags=re.MULTILINE):
        print("FIX FAILED: 'DB_TIMEOUT' not found in demo_app/app/config.py")
        return False

    updated = re.sub(pattern, "DB_TIMEOUT = 5.0", text, flags=re.MULTILINE)
    CONFIG_PATH.write_text(updated, encoding="utf-8")
    print("FIX APPLIED: Set DB_TIMEOUT = 5.0 in demo_app/app/config.py")
    return True


if __name__ == "__main__":
    sys.exit(0 if apply_fix() else 1)