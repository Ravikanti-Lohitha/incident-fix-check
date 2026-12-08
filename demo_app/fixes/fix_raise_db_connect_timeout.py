import re
import sys
from pathlib import Path

CONFIG_PATH = Path("demo_app/app/config.py")


def apply_fix(config_path: Path = CONFIG_PATH) -> bool:
    text = config_path.read_text(encoding="utf-8")
    pattern = r"^DB_CONNECT_TIMEOUT\s*=.*$"
    if not re.search(pattern, text, flags=re.MULTILINE):
        print(f"FIX FAILED: 'DB_CONNECT_TIMEOUT' not found in {config_path}")
        return False

    updated = re.sub(pattern, "DB_CONNECT_TIMEOUT = 5.0", text, flags=re.MULTILINE)
    config_path.write_text(updated, encoding="utf-8")
    print(f"FIX APPLIED: Set DB_CONNECT_TIMEOUT = 5.0 in {config_path}")
    return True


if __name__ == "__main__":
    sys.exit(0 if apply_fix() else 1)