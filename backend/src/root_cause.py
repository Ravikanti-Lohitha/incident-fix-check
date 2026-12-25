from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from drain3 import TemplateMiner
from backend.src.log_adapters import parse_log_line, preprocess_logs
from drain3.template_miner_config import TemplateMinerConfig

TAXONOMY_PATH = Path(__file__).resolve().parents[2] / "eval" / "root_cause_taxonomy.json"

CLASS_DISPLAY_NAMES: dict[str, str] = {
    "pool_exhaustion": "Connection / Worker Pool Exhaustion",
    "timeout": "Query / Connection Timeout",
    "missing_file": "Missing File or Directory",
    "db_lock": "Database Lock / Contention",
    "invalid_input": "Invalid Parameter / Value",
    "missing_field": "Schema / Missing Required Field",
    "permission_or_auth": "Permission / Authentication Failure",
    "unknown": "Unknown / Insufficient Evidence",
}

_FAULT_LEVELS: frozenset[str] = frozenset({"ERROR", "FATAL", "PANIC", "CRITICAL"})

_HTTP_422_PATTERN = (
    r"(?:\b(?:http(?:/\d(?:\.\d)?)?|status(?:[_\s]?code)?|code|response|returned)[\x22\x27]?\s*[:=]?\s*[\x22\x27]?422\b"
    r"|\b422\s+unprocessable\b)"
)
_HTTP_5XX_PATTERN = (
    r"(?:\b(?:http(?:/\d(?:\.\d)?)?|status(?:[_\s]?code)?|code|response|returned)[\x22\x27]?\s*[:=]?\s*[\x22\x27]?(?:500|503)\b"
    r"|\b(?:500\s+internal\s+server\s+error|503\s+service\s+unavailable)\b)"
)

_HTTP_422_RE = re.compile(_HTTP_422_PATTERN, re.IGNORECASE)

_ERROR_MARKER_RE_V1 = re.compile(
    r"\b(ERROR|FATAL|PANIC|CRITICAL|EXCEPTION|TRACEBACK|500|503)\b",
    re.IGNORECASE,
)

_ERROR_MARKER_RE = re.compile(
    r"\b(?:ERROR|FATAL|PANIC|CRITICAL|EXCEPTION|TRACEBACK)\b|" + _HTTP_5XX_PATTERN,
    re.IGNORECASE,
)

_BOOTSTRAP_INFO_RE = re.compile(
    r'selecting default max_connections|database system is ready to accept connections|no usable system locales were found|enabling "trust" authentication for local connections|listening on (ipv4|ipv6|unix) address',
    re.IGNORECASE,
)

_CLASS_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "pool_exhaustion": [
        re.compile(r"pool[_\s-]?(size|cap|exhaust|saturat|full)|in_use=\d+\s+of\s+pool_size=\d+|too many clients|remaining connection slots|too many connections|(?:exceeded|limit|exhausted|saturation).*max_connections|max_connections.*(?:exceeded|limit|exhausted|reached)", re.IGNORECASE),
    ],
    "timeout": [
        re.compile(r"timed?\s*out|timeout|statement timeout|canceling statement due to|deadline exceeded|connect_timeout|max_execution_time|execution time exceeded", re.IGNORECASE),
    ],
    "missing_file": [
        re.compile(
            r"filenotfounderror|no such file or directory|cannot open file|enoent|"
            r"missing.*(file|directory|dir|socket)|"
            r"(?:(?:file|directory|dir|path|socket|folder|script|binary|library|module|config(?:uration)?\s+file|control\s+file)\b[^\n]{0,80}\bdoes not exist\b|"
            r"\bcould not open\b[^\n]{0,80}\bdoes not exist\b)",
            re.IGNORECASE,
        ),
    ],
    "db_lock": [
        re.compile(r"database is locked|\bdeadlock\b|could not obtain lock|lock wait timeout|operationalerror.*lock|row lock", re.IGNORECASE),
    ],
    "invalid_input": [
        re.compile(r"invalid payment amount|amount must be positive|invalid value for parameter|out of range|syntax error at or near|incorrect .* value|rejected .* amount|unrecognized configuration parameter|unknown variable", re.IGNORECASE),
    ],
    "missing_field": [
        re.compile(_HTTP_422_PATTERN + r"|unprocessable entity|field required|missing required|doesn't have a default value|null value in column|not-null constraint|unrecognized configuration parameter", re.IGNORECASE),
    ],
    "permission_or_auth": [
        re.compile(r"permission denied|access denied|authentication failed|password authentication|not authorized|eacces|eperm|insufficient privilege", re.IGNORECASE),
    ],
}

_BASE_CLASS_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    cls_id: list(pats) for cls_id, pats in _CLASS_PATTERNS.items()
}

# Added after seeing FRESH-01..16; FRESH-01..16 are now DEV data.
_FRESH_DEV_PHRASING_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "invalid_input": [
        re.compile(
            r"invalid\s+input\s+(?:syntax|value)|invalid\s+syntax\s+for\s+type",
            re.IGNORECASE,
        ),
    ],
    "pool_exhaustion": [
        re.compile(
            r"(?:exceeded|reached|limit|exhausted).{0,40}max_user_connections|max_user_connections.{0,40}(?:exceeded|reached|limit|exhausted)",
            re.IGNORECASE,
        ),
    ],
    "db_lock": [
        re.compile(
            r"lock(?:\(s\)|\s+s|s)?\s+could\s+not\s+be\s+acquired|could\s+not\s+(?:obtain|acquire)\s+(?:a\s+)?lock|lock(?:\(s\)|\s+s|s)?\b.{0,80}\bnowait\b|\bnowait\b.{0,80}\block(?:\(s\)|\s+s|s)?\b",
            re.IGNORECASE,
        ),
    ],
    "missing_field": [
        re.compile(
            r"(?:column|field|attribute|parameter)\s+\S+\s+cannot\s+be\s+null|cannot\s+insert\s+null\s+into",
            re.IGNORECASE,
        ),
    ],
    "permission_or_auth": [
        re.compile(
            r"\b(?:command|privilege(?:s)?)\s+denied\s+(?:to|for)\s+user\b",
            re.IGNORECASE,
        ),
    ],
}
for _cls_id, _extra_pats in _FRESH_DEV_PHRASING_PATTERNS.items():
    _CLASS_PATTERNS[_cls_id].extend(_extra_pats)

_CLASS_PATTERNS_V1: dict[str, list[re.Pattern[str]]] = {
    **_CLASS_PATTERNS,
    "missing_field": [
        re.compile(r"422|unprocessable entity|field required|missing required|doesn't have a default value|null value in column|not-null constraint|unrecognized configuration parameter", re.IGNORECASE),
        *_FRESH_DEV_PHRASING_PATTERNS["missing_field"],
    ],
}


@dataclass
class CauseCandidate:
    cause_class: str
    display_name: str
    confidence: float
    evidence_for: list[str] = field(default_factory=list)
    evidence_against: list[str] = field(default_factory=list)
    matched_templates: list[str] = field(default_factory=list)
    matched_incidents: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RootCauseAnalysis:
    top_cause_class: str
    top_confidence: float
    abstained: bool
    healthy_window_lines: int
    error_window_lines: int
    surging_templates: list[dict[str, Any]] = field(default_factory=list)
    ranked_candidates: list[CauseCandidate] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "top_cause_class": self.top_cause_class,
            "top_confidence": self.top_confidence,
            "abstained": self.abstained,
            "healthy_window_lines": self.healthy_window_lines,
            "error_window_lines": self.error_window_lines,
            "surging_templates": self.surging_templates,
            "ranked_candidates": [c.to_dict() for c in self.ranked_candidates],
        }


def load_valid_classes() -> set[str]:
    if TAXONOMY_PATH.exists():
        data = json.loads(TAXONOMY_PATH.read_text(encoding="utf-8"))
        return {c["id"] for c in data.get("classes", [])}
    return set(CLASS_DISPLAY_NAMES.keys())


def infer_cause_class(text: str, class_order: str = "v2") -> str:
    """Map an incident description or log snippet to one of the 8 taxonomy classes."""
    if class_order not in ("v1", "v2"):
        raise ValueError(f"Unsupported class_order: {class_order!r}. Use 'v1' or 'v2'.")
    if not text or not text.strip():
        return "unknown"
    lower = text.lower()
    # Explicit priority checks for overlapping phrases
    if any(k in lower for k in ("database is locked", "deadlock", "write contention", "lock wait timeout")):
        return "db_lock"
    if ("pool" in lower and any(k in lower for k in ("exhaust", "saturat", "too small", "cap", "pool_size", "too many clients", "max_connections"))) or "remaining connection slots" in lower:
        return "pool_exhaustion"
    if "no such file" in lower or "filenotfound" in lower or ("directory" in lower and "missing" in lower):
        return "missing_file"
    if class_order == "v1":
        if _HTTP_422_RE.search(text) or "required field" in lower or "schema" in lower or "default currency" in lower:
            return "missing_field"
        if ("invalid" in lower and "amount" in lower) or "unrecognized configuration parameter" in lower or "unknown variable" in lower:
            return "invalid_input"
        if any(k in lower for k in ("permission denied", "access denied", "authentication failed")):
            return "permission_or_auth"
        if "timed out" in lower or "timeout" in lower or "slow database queries" in lower:
            return "timeout"
    else:
        # v2: check specific error phrases before broad fallback words like "schema"
        if any(k in lower for k in ("permission denied", "access denied", "authentication failed")):
            return "permission_or_auth"
        if ("invalid" in lower and "amount" in lower) or "unrecognized configuration parameter" in lower or "unknown variable" in lower:
            return "invalid_input"
        if _HTTP_422_RE.search(text) or "required field" in lower or "default currency" in lower:
            return "missing_field"
        if "timed out" in lower or "timeout" in lower or "slow database queries" in lower:
            return "timeout"
        if "schema" in lower:
            return "missing_field"

    best_cls = "unknown"
    best_hits = 0
    for cls_id, patterns in _CLASS_PATTERNS.items():
        hits = sum(1 for p in patterns if p.search(text))
        if hits > best_hits:
            best_hits = hits
            best_cls = cls_id
    return best_cls


def _build_drain_miner() -> TemplateMiner:
    cfg = TemplateMinerConfig()
    cfg.drain_sim_th = 0.4
    cfg.drain_depth = 4
    cfg.drain_max_children = 100
    cfg.drain_extra_delimiters = ["=", ":", "[", "]", "(", ")"]
    return TemplateMiner(persistence_handler=None, config=cfg)


def _strip_log_header(line: str) -> str:
    # Delegate header stripping to the multi-software log adapter (PostgreSQL, MySQL, demo_app, generic)
    parsed = parse_log_line(line)
    return parsed.message or line.strip()


def analyze_windows_with_drain3(
    raw_logs: str,
    preprocess: str = "v1",
    header_strip: str = "v2",
) -> dict[str, Any]:
    """Split logs into healthy vs. error windows and compute Drain3 template frequency lift."""
    if header_strip not in ("v1", "v2"):
        raise ValueError(f"Unsupported header_strip: {header_strip!r}. Use 'v1' or 'v2'.")
    cleaned_logs = preprocess_logs(raw_logs, preprocess=preprocess)
    lines = [ln.strip() for ln in cleaned_logs.splitlines() if ln.strip()]
    if not lines:
        return {"healthy_lines": [], "error_lines": [], "surging_templates": []}

    err_marker_re = _ERROR_MARKER_RE_V1 if header_strip == "v1" else _ERROR_MARKER_RE
    class_patterns = _CLASS_PATTERNS_V1 if header_strip == "v1" else _CLASS_PATTERNS

    def _is_fault_line(line: str) -> bool:
        if header_strip == "v1":
            if _BOOTSTRAP_INFO_RE.search(line):
                return False
            return bool(
                err_marker_re.search(line)
                or any(p.search(line) for pats in class_patterns.values() for p in pats)
            )
        parsed = parse_log_line(line)
        body = _strip_log_header(line)
        if _BOOTSTRAP_INFO_RE.search(body):
            return False
        if parsed.level in _FAULT_LEVELS:
            return True
        return bool(
            err_marker_re.search(body)
            or any(p.search(body) for pats in class_patterns.values() for p in pats)
        )

    first_err_idx: int | None = None
    for idx, ln in enumerate(lines):
        if _is_fault_line(ln):
            first_err_idx = idx
            break

    if first_err_idx is None:
        healthy_lines = lines
        error_lines: list[str] = []
    elif first_err_idx == 0:
        # Single-window fault snippet: separate non-fault lines from fault lines
        healthy_lines = [ln for ln in lines if not _is_fault_line(ln)]
        error_lines = [ln for ln in lines if ln not in healthy_lines]
    else:
        healthy_lines = lines[:first_err_idx]
        error_lines = lines[first_err_idx:]

    miner = _build_drain_miner()
    healthy_counts: Counter[str] = Counter()
    error_counts: Counter[str] = Counter()

    for ln in healthy_lines:
        res = miner.add_log_message(_strip_log_header(ln))
        healthy_counts[res["template_mined"]] += 1

    for ln in error_lines:
        res = miner.add_log_message(_strip_log_header(ln))
        error_counts[res["template_mined"]] += 1

    h_total = max(1, len(healthy_lines))
    e_total = max(1, len(error_lines))
    surging: list[dict[str, Any]] = []
    for tmpl, e_cnt in error_counts.items():
        h_cnt = healthy_counts.get(tmpl, 0)
        e_rate = e_cnt / e_total
        h_rate = (h_cnt / h_total) if healthy_lines else 0.0
        lift = round(e_rate - h_rate, 4)
        surging.append(
            {
                "template": tmpl,
                "error_count": e_cnt,
                "healthy_count": h_cnt,
                "lift": lift,
                "inferred_class": infer_cause_class(tmpl),
            }
        )
    surging.sort(key=lambda x: (x["lift"], x["error_count"]), reverse=True)
    return {
        "healthy_lines": healthy_lines,
        "error_lines": error_lines,
        "surging_templates": surging,
    }


def _query_similar_incidents(
    query_text: str,
    retriever: Any | None,
    top_k: int = 3,
    exclude_incident_ids: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    if not query_text.strip():
        return []
    try:
        if retriever is None:
            from backend.src.retriever import HybridRetriever
            retriever = HybridRetriever()
        search_fn = getattr(retriever, "search", None) or getattr(retriever, "retrieve", None)
        if search_fn is None:
            return []
        excluded = set(exclude_incident_ids) if exclude_incident_ids else set()
        if excluded:
            try:
                raw_hits = search_fn(
                    query_text,
                    top_k=top_k,
                    mode="hybrid",
                    exclude_incident_ids=excluded,
                )
            except TypeError:
                try:
                    raw_hits = search_fn(query_text, top_k=max(top_k + len(excluded), 20), mode="hybrid")
                except TypeError:
                    raw_hits = search_fn(query_text, top_k=max(top_k + len(excluded), 20))
                raw_hits = [
                    h for h in (raw_hits or [])
                    if (h.get("incident_id") if isinstance(h, dict) else getattr(h, "incident_id", None)) not in excluded
                ]
        else:
            try:
                raw_hits = search_fn(query_text, top_k=top_k, mode="hybrid")
            except TypeError:
                raw_hits = search_fn(query_text, top_k=top_k)
        results: list[dict[str, Any]] = []
        for item in raw_hits or []:
            if isinstance(item, dict):
                d = dict(item)
            elif hasattr(item, "__dict__"):
                d = dict(item.__dict__)
            else:
                continue
            inc = d.get("incident")
            if isinstance(inc, dict):
                d = {**inc, **d}
            elif hasattr(inc, "__dict__"):
                d = {**inc.__dict__, **d}
            if "score" not in d:
                for k in ("hybrid_score", "combined_score", "rrf_score", "similarity"):
                    if k in d and d[k] is not None:
                        d["score"] = float(d[k])
                        break
            results.append(d)
        return results[:top_k]
    except Exception:
        return []


def rank_root_causes(
    raw_logs: str,
    retriever: Any | None = None,
    abstain_threshold: float = 0.50,
    exclude_incident_ids: Iterable[str] | None = None,
    preprocess: str = "v1",
    bonus_mode: str = "v1",
    header_strip: str = "v2",
) -> RootCauseAnalysis:
    """Rank root-cause classes using Drain3 templates, window lift, retrieval, and rule cues."""
    if bonus_mode not in ("v1", "v2"):
        raise ValueError(f"Unsupported bonus_mode: {bonus_mode!r}. Use 'v1' or 'v2'.")
    if header_strip not in ("v1", "v2"):
        raise ValueError(f"Unsupported header_strip: {header_strip!r}. Use 'v1' or 'v2'.")
    try:
        win = analyze_windows_with_drain3(raw_logs, preprocess=preprocess, header_strip=header_strip)
    except TypeError:
        if header_strip != "v2":
            raise
        win = analyze_windows_with_drain3(raw_logs, preprocess=preprocess)
    healthy_lines = win["healthy_lines"]
    error_lines = win["error_lines"]
    surging = win["surging_templates"]

    if not error_lines:
        unk = CauseCandidate(
            cause_class="unknown",
            display_name=CLASS_DISPLAY_NAMES["unknown"],
            confidence=0.25,
            evidence_for=[f"Inspected {len(healthy_lines)} log line(s); no error or fault window detected"],
            evidence_against=["No error severity markers or fault templates surged"],
        )
        return RootCauseAnalysis(
            top_cause_class="unknown",
            top_confidence=0.25,
            abstained=True,
            healthy_window_lines=len(healthy_lines),
            error_window_lines=0,
            surging_templates=[],
            ranked_candidates=[unk],
        )

    valid_classes = [c for c in load_valid_classes() if c != "unknown"]
    scores: dict[str, float] = {c: 0.0 for c in valid_classes}
    ev_for: dict[str, list[str]] = {c: [] for c in valid_classes}
    ev_against: dict[str, list[str]] = {c: [] for c in valid_classes}
    tmpl_hits: dict[str, list[str]] = {c: [] for c in valid_classes}
    inc_hits: dict[str, list[str]] = {c: [] for c in valid_classes}

    # Signal 1: Drain3 template frequency lift between error and healthy windows
    for item in surging:
        cls_id = item["inferred_class"]
        if cls_id in scores and item["lift"] > 0:
            scores[cls_id] += 0.35 * min(1.0, item["lift"] + 0.25)
            tmpl_hits[cls_id].append(item["template"])
            ev_for[cls_id].append(
                f"Template surged in error window ({item['error_count']} vs {item['healthy_count']} healthy): {item['template']}"
            )

    # Signal 3: General multi-software rule cues across error lines
    class_patterns = _CLASS_PATTERNS_V1 if header_strip == "v1" else _CLASS_PATTERNS
    if header_strip == "v2":
        error_blob = "\n".join(_strip_log_header(ln) for ln in error_lines)
    else:
        error_blob = "\n".join(error_lines)
    for cls_id, patterns in class_patterns.items():
        matched_cnt = sum(1 for p in patterns if p.search(error_blob))
        if matched_cnt > 0:
            scores[cls_id] += 0.35
            ev_for[cls_id].append(f"Matched {matched_cnt} fault signature pattern(s) in error window")

    # Record whether each class has local log evidence (Drain3 surge lift or fault regex cue)
    has_local_evidence = {c: (scores[c] > 0.0) for c in valid_classes}

    # Signal 2: Similar-incident retrieval (capped at 0.30 per class so RRF rank alone cannot override abstention)
    query_parts = [s["template"] for s in surging[:2]] + error_lines[:2]
    hits = _query_similar_incidents(
        " ".join(query_parts),
        retriever=retriever,
        top_k=3,
        exclude_incident_ids=exclude_incident_ids,
    )
    ret_bonus: dict[str, float] = {c: 0.0 for c in valid_classes}
    for rank_idx, hit in enumerate(hits):
        inc_id = str(hit.get("incident_id", f"HIT-{rank_idx+1}"))
        explicit_cls = str(hit.get("cause_class", "")).strip()
        inferred = explicit_cls if explicit_cls in scores else infer_cause_class(
            f"{hit.get('root_cause', '')} {hit.get('symptom', '')}"
        )
        sim_score = float(hit.get("score", hit.get("hybrid_score", 0.5)))
        if inferred in scores and sim_score > 0.005:
            if bonus_mode == "v2" and not has_local_evidence[inferred]:
                continue
            norm_sim = min(1.0, sim_score * 30.0) if sim_score < 0.1 else min(1.0, sim_score)
            weight = (0.25 / (rank_idx + 1)) * max(0.35, norm_sim)
            ret_bonus[inferred] = min(0.30, ret_bonus[inferred] + weight)
            if inc_id not in inc_hits[inferred]:
                inc_hits[inferred].append(inc_id)
                ev_for[inferred].append(
                    f"Similar past incident {inc_id} matched (score={sim_score:.2f}): {hit.get('root_cause', '')[:80]}"
                )
    for cls_id, bonus in ret_bonus.items():
        scores[cls_id] += bonus

    # Add counter-evidence when healthy traffic still succeeded during the error window
    healthy_in_err = sum(
        1 for ln in error_lines
        if any(tok in ln.upper() for tok in (" 200 ", "SUCCESS", "COMMITTED", "CHECKPOINT COMPLETE"))
    )

    candidates: list[CauseCandidate] = []
    for cls_id in valid_classes:
        raw_sc = scores[cls_id]
        if raw_sc <= 0.0:
            continue
        conf = round(min(0.95, raw_sc), 2)
        against = list(ev_against[cls_id])
        if healthy_in_err > 0:
            against.append(f"{healthy_in_err} successful operation(s) also logged during error window")
        if not inc_hits[cls_id]:
            against.append("No matching historical incident in knowledge base")
        candidates.append(
            CauseCandidate(
                cause_class=cls_id,
                display_name=CLASS_DISPLAY_NAMES[cls_id],
                confidence=conf,
                evidence_for=ev_for[cls_id],
                evidence_against=against,
                matched_templates=tmpl_hits[cls_id],
                matched_incidents=inc_hits[cls_id],
            )
        )

    candidates.sort(key=lambda c: c.confidence, reverse=True)

    # Signal 4: Abstain with low-confidence 'unknown' when evidence is absent or below threshold
    if not candidates or candidates[0].confidence < abstain_threshold:
        best_conf = candidates[0].confidence if candidates else 0.0
        unk_conf = round(max(0.20, min(0.45, 0.45 - best_conf * 0.2)), 2)
        unk = CauseCandidate(
            cause_class="unknown",
            display_name=CLASS_DISPLAY_NAMES["unknown"],
            confidence=unk_conf,
            evidence_for=[
                f"Analyzed {len(error_lines)} error line(s) across {len(surging)} Drain3 template(s)",
                "Top candidate confidence fell below abstention threshold",
            ],
            evidence_against=["Insufficient or ambiguous fault evidence; human inspection recommended"],
            matched_templates=[s["template"] for s in surging[:2]],
        )
        ranked = [unk] + candidates
        return RootCauseAnalysis(
            top_cause_class="unknown",
            top_confidence=unk_conf,
            abstained=True,
            healthy_window_lines=len(healthy_lines),
            error_window_lines=len(error_lines),
            surging_templates=surging[:5],
            ranked_candidates=ranked,
        )

    return RootCauseAnalysis(
        top_cause_class=candidates[0].cause_class,
        top_confidence=candidates[0].confidence,
        abstained=False,
        healthy_window_lines=len(healthy_lines),
        error_window_lines=len(error_lines),
        surging_templates=surging[:5],
        ranked_candidates=candidates,
    )
