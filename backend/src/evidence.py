import re
from dataclasses import asdict, dataclass, field


@dataclass
class RootCauseEstimate:
    cause: str
    confidence: float
    evidence_for: list[str] = field(default_factory=list)
    evidence_against: list[str] = field(default_factory=list)


@dataclass
class LogEvidence:
    total_lines: int
    error_count: int
    warning_count: int
    success_count: int
    timeout_count: int
    invalid_amount_count: int
    missing_field_count: int
    max_pool_in_use: int | None
    pool_size_seen: int | None
    first_error_time: str | None
    last_error_time: str | None
    ranked_causes: list[RootCauseEstimate] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


_TIMESTAMP_RE = re.compile(r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?)")
_POOL_RE = re.compile(r"in_use=(\d+)\s+of\s+pool_size=(\d+)")


def extract_evidence(raw_logs: str) -> LogEvidence:
    """Compute structured log metrics and rule-based root-cause estimates."""
    lines = [line.strip() for line in raw_logs.splitlines() if line.strip()]

    error_count = 0
    warning_count = 0
    success_count = 0
    timeout_count = 0
    invalid_amount_count = 0
    missing_field_count = 0
    max_pool_in_use: int | None = None
    pool_size_seen: int | None = None
    first_error_time: str | None = None
    last_error_time: str | None = None

    for line in lines:
        upper = line.upper()
        is_err = "ERROR" in upper or "503" in upper or "500" in upper
        if is_err:
            error_count += 1
            ts_match = _TIMESTAMP_RE.search(line)
            if ts_match:
                ts = ts_match.group(1)
                if first_error_time is None:
                    first_error_time = ts
                last_error_time = ts
        if "WARNING" in upper:
            warning_count += 1
        if "PAYMENT PROCESSED" in upper or "STATUS=SUCCESS" in upper or " 200 " in upper:
            success_count += 1
        if "TIMED OUT" in upper or "TIMEOUT" in upper:
            timeout_count += 1
        if "INVALID PAYMENT AMOUNT" in upper or "AMOUNT MUST BE POSITIVE" in upper:
            invalid_amount_count += 1
        if "422" in upper or "FIELD REQUIRED" in upper or "MISSING" in upper:
            missing_field_count += 1

        pool_match = _POOL_RE.search(line)
        if pool_match:
            in_use = int(pool_match.group(1))
            pool_sz = int(pool_match.group(2))
            if max_pool_in_use is None or in_use > max_pool_in_use:
                max_pool_in_use = in_use
            pool_size_seen = pool_sz

    causes: list[RootCauseEstimate] = []

    # Candidate 1: Connection pool exhaustion
    if timeout_count > 0:
        ev_for = [f"{timeout_count} timeout error(s) observed in logs"]
        ev_against = []
        conf = 0.65
        if max_pool_in_use is not None and pool_size_seen is not None:
            if max_pool_in_use >= pool_size_seen:
                ev_for.append(f"Pool reached capacity (in_use={max_pool_in_use} of pool_size={pool_size_seen})")
                conf = 0.80
            else:
                ev_against.append(f"Pool below capacity (in_use={max_pool_in_use} of pool_size={pool_size_seen})")
                conf = 0.45
        if success_count > 0:
            ev_against.append(f"{success_count} payment(s) still succeeded during window")
        causes.append(
            RootCauseEstimate(
                cause="Connection pool exhausted under concurrent load",
                confidence=round(conf, 2),
                evidence_for=ev_for,
                evidence_against=ev_against,
            )
        )
        causes.append(
            RootCauseEstimate(
                cause="Slow database queries or tight DB timeout threshold",
                confidence=round(max(0.15, 0.90 - conf), 2),
                evidence_for=[f"{timeout_count} database timeout(s) recorded"],
                evidence_against=["No explicit slow-query duration logged"] if max_pool_in_use else [],
            )
        )

    # Candidate 2: Invalid payment amount
    if invalid_amount_count > 0:
        causes.append(
            RootCauseEstimate(
                cause="Client submitted invalid (non-positive) payment amount",
                confidence=0.85,
                evidence_for=[f"{invalid_amount_count} invalid-amount rejection(s) in logs"],
                evidence_against=[f"{error_count} server-side error(s) also present"] if error_count > 0 else [],
            )
        )

    # Candidate 3: Schema / missing field
    if missing_field_count > 0:
        causes.append(
            RootCauseEstimate(
                cause="Missing required field in POST /pay request payload",
                confidence=0.80,
                evidence_for=[f"{missing_field_count} schema/missing-field indicator(s) in logs"],
                evidence_against=[],
            )
        )

    # Fallback if no known pattern matched
    if not causes:
        causes.append(
            RootCauseEstimate(
                cause="Unclassified application error (manual log inspection required)",
                confidence=0.30,
                evidence_for=[f"{error_count} error(s) and {warning_count} warning(s) found"],
                evidence_against=["No known timeout, pool, or validation signature matched"],
            )
        )

    causes.sort(key=lambda c: c.confidence, reverse=True)

    return LogEvidence(
        total_lines=len(lines),
        error_count=error_count,
        warning_count=warning_count,
        success_count=success_count,
        timeout_count=timeout_count,
        invalid_amount_count=invalid_amount_count,
        missing_field_count=missing_field_count,
        max_pool_in_use=max_pool_in_use,
        pool_size_seen=pool_size_seen,
        first_error_time=first_error_time,
        last_error_time=last_error_time,
        ranked_causes=causes,
    )