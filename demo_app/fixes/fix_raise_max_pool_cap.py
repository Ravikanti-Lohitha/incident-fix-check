import re
import sys
from pathlib import Path

DB_PATH = Path("demo_app/app/db.py")


def apply_fix(db_path: Path = DB_PATH) -> bool:
    text = db_path.read_text(encoding="utf-8")
    pattern = r"^MAX_POOL_CAP\s*=.*$"
    if not re.search(pattern, text, flags=re.MULTILINE):
        print(f"FIX FAILED: 'MAX_POOL_CAP' not found in {db_path}")
        return False

    updated = re.sub(pattern, "MAX_POOL_CAP = 20", text, flags=re.MULTILINE)
    db_path.write_text(updated, encoding="utf-8")
    print(f"FIX APPLIED: Set MAX_POOL_CAP = 20 in {db_path}")
    return True


if __name__ == "__main__":
    sys.exit(0 if apply_fix() else 1)