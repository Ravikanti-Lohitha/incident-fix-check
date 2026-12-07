import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from drain3 import TemplateMiner
from drain3.template_miner_config import TemplateMinerConfig

# Regex patterns for version tags, timestamps, log levels, and sensitive data
VERSION_RE = re.compile(r"\[app=(v\d+\.\d+(?:\.\d+)?)\]")
TIMESTAMP_RE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
LEVEL_RE = re.compile(r"\b(DEBUG|INFO|WARNING|ERROR|CRITICAL)\b")

SECRET_RE = re.compile(
    r"(?i)(password|passwd|token|api_key|secret)\s*=\s*\S+"
)
IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
USER_ID_RE = re.compile(r"\buser_id=\S+")
NUM_ID_RE = re.compile(r"\bid=\d+\b")


def mask_sensitive(line: str) -> str:
    """Mask secrets, IPs, user IDs, and numeric IDs before parsing."""
    line = SECRET_RE.sub(r"\1=<SECRET>", line)
    line = IP_RE.sub("<IP>", line)
    line = USER_ID_RE.sub("user_id=<USER_ID>", line)
    line = NUM_ID_RE.sub("id=<ID>", line)
    return line


def detect_version(lines: list[str]) -> dict:
    """
    Detect app version from [app=vX.Y] tags.
    - 1 unique version  -> status='detected', version='vX.Y'
    - 0 versions        -> status='none', version=None
    - >1 versions       -> status='multiple', version=None (never guess)
    """
    found = sorted({m.group(1) for line in lines for m in VERSION_RE.finditer(line)})
    if len(found) == 1:
        return {"version": found[0], "status": "detected", "found_versions": found}
    if len(found) == 0:
        return {"version": None, "status": "none", "found_versions": []}
    return {"version": None, "status": "multiple", "found_versions": found}


def _strip_prefix(line: str) -> str:
    """Remove leading timestamp so Drain3 focuses on the log message."""
    return re.sub(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:,\d+)?\s*", "", line).strip()


def _create_miner() -> TemplateMiner:
    config = TemplateMinerConfig()
    config.drain_sim_th = 0.5
    config.drain_depth = 4
    return TemplateMiner(config=config)


def parse_logs(raw_text: str, window_seconds: int = 10) -> dict:
    """
    Mask sensitive data, detect version, extract Drain3 templates,
    and group log entries into fixed time windows.
    """
    raw_lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    version_info = detect_version(raw_lines)

    miner = _create_miner()
    parsed_lines = []
    windows_map = defaultdict(list)

    for idx, raw_line in enumerate(raw_lines):
        masked = mask_sensitive(raw_line)
        ts_match = TIMESTAMP_RE.match(masked)
        lvl_match = LEVEL_RE.search(masked)

        timestamp = (
            datetime.strptime(ts_match.group(1), "%Y-%m-%d %H:%M:%S")
            if ts_match
            else None
        )
        level = lvl_match.group(1) if lvl_match else "INFO"

        body = _strip_prefix(masked)
        result = miner.add_log_message(body)
        template = result["template_mined"]
        cluster_id = result["cluster_id"]

        entry = {
            "line_no": idx + 1,
            "timestamp": timestamp.isoformat() if timestamp else None,
            "level": level,
            "masked_line": masked,
            "template": template,
            "cluster_id": cluster_id,
        }
        parsed_lines.append(entry)

        # Group into fixed time buckets (fallback to bucket 0 if no timestamp)
        if timestamp:
            bucket = int(timestamp.timestamp() // window_seconds) * window_seconds
            bucket_label = datetime.fromtimestamp(bucket).isoformat()
        else:
            bucket_label = "no_timestamp"
        windows_map[bucket_label].append(entry)

    windows = []
    for bucket_label in sorted(windows_map.keys()):
        items = windows_map[bucket_label]
        error_count = sum(1 for x in items if x["level"] in ("ERROR", "CRITICAL"))
        warning_count = sum(1 for x in items if x["level"] == "WARNING")
        unique_templates = len({x["template"] for x in items})
        windows.append(
            {
                "window_start": bucket_label,
                "line_count": len(items),
                "error_count": error_count,
                "warning_count": warning_count,
                "unique_templates": unique_templates,
                "templates": sorted({x["template"] for x in items}),
            }
        )

    return {
        "version_info": version_info,
        "total_lines": len(parsed_lines),
        "unique_templates": sorted({x["template"] for x in parsed_lines}),
        "windows": windows,
        "lines": parsed_lines,
    }


if __name__ == "__main__":
    sample_path = Path("demo_app/samples/sample_v2_timeout.log")
    text = sample_path.read_text(encoding="utf-8")
    parsed = parse_logs(text)
    print("Version info:", parsed["version_info"])
    print("Total lines:", parsed["total_lines"])
    print("Unique templates:")
    for t in parsed["unique_templates"]:
        print("  -", t)
    print("Windows:", len(parsed["windows"]))
    for w in parsed["windows"]:
        print(" ", {k: v for k, v in w.items() if k != "templates"})