import re
import sys
from pathlib import Path

CONFIG_PATH = Path("demo_app/app/config.py")


def apply_fix() -> bool:
    text = CONFIG_PATH.read_text(encoding="utf-8")
    pattern = r"^POOL_SIZE\s*=.*$"
    if not re.search(pattern, text, flags=re.MULTILINE):
        print("FIX FAILED: 'POOL_SIZE' not found in demo_app/app/config.py")
        return False

    updated = re.sub(pattern, "POOL_SIZE = 15", text, flags=re.MULTILINE)
    CONFIG_PATH.write_text(updated, encoding="utf-8")
    print("FIX APPLIED: Set POOL_SIZE = 15 in demo_app/app/config.py")
    return True


if __name__ == "__main__":
    sys.exit(0 if apply_fix() else 1)