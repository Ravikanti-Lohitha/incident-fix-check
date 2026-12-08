import re
import sys
from pathlib import Path

CONFIG_PATH = Path("demo_app/app/config.py")


def apply_fix(config_path: Path = CONFIG_PATH) -> bool:
    text = config_path.read_text(encoding="utf-8")
    pattern = r"^DEFAULT_CURRENCY\s*=.*$"
    if not re.search(pattern, text, flags=re.MULTILINE):
        print(f"FIX FAILED: 'DEFAULT_CURRENCY' not found in {config_path}")
        return False

    updated = re.sub(pattern, 'DEFAULT_CURRENCY = "INR"', text, flags=re.MULTILINE)
    config_path.write_text(updated, encoding="utf-8")
    print(f'FIX APPLIED: Set DEFAULT_CURRENCY = "INR" in {config_path}')
    return True


if __name__ == "__main__":
    sys.exit(0 if apply_fix() else 1)