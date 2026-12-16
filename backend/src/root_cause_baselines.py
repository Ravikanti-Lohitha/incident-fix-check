from __future__ import annotations

import json
import os
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx

from backend.src.root_cause import (
    _build_drain_miner,
    _query_similar_incidents,
    _strip_log_header,
    analyze_windows_with_drain3,
    infer_cause_class,
    load_valid_classes,
)

_KEYWORD_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("db_lock", ("database is locked", "deadlock", "lock wait timeout", "could not obtain lock")),
    ("pool_exhaustion", ("pool_size", "max_pool_cap", "too many clients", "too many connections", "pool exhausted", "pool saturated")),
    ("missing_file", ("filenotfounderror", "no such file or directory", "cannot open file", "does not exist")),
    ("permission_or_auth", ("permission denied", "access denied", "authentication failed", "insufficient privilege")),
    ("missing_field", ("422", "field required", "missing required", "doesn't have a default value", "null value in column")),
    ("invalid_input", ("invalid payment amount", "amount must be positive", "invalid value", "out of range", "syntax error")),
    ("timeout", ("timed out", "timeout", "deadline exceeded", "canceling statement")),
]


@dataclass
class BaselinePrediction:
    method: str
    top_cause_class: str
    ranked_classes: list[str]
    confidence: float
    abstained: bool
    status: str = "OK"
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def baseline_keyword_rules(raw_logs: str) -> BaselinePrediction:
    """Baseline 1: Simple substring keyword rules over the log text."""
    lower = raw_logs.lower()
    matched: list[str] = []
    for cls_id, keywords in _KEYWORD_RULES:
        if any(kw in lower for kw in keywords):
            matched.append(cls_id)

    if not matched:
        return BaselinePrediction(
            method="B_rc_keyword",
            top_cause_class="unknown",
            ranked_classes=["unknown"],
            confidence=0.25,
            abstained=True,
        )

    return BaselinePrediction(
        method="B_rc_keyword",
        top_cause_class=matched[0],
        ranked_classes=matched[:3],
        confidence=0.70,
        abstained=False,
    )


def baseline_drain3_frequency(raw_logs: str) -> BaselinePrediction:
    """Baseline 2: Rank cause classes solely by raw Drain3 template frequency in the error window."""
    win = analyze_windows_with_drain3(raw_logs)
    error_lines = win["error_lines"]
    if not error_lines:
        return BaselinePrediction(
            method="B_rc_drain3_freq",
            top_cause_class="unknown",
            ranked_classes=["unknown"],
            confidence=0.25,
            abstained=True,
        )

    miner = _build_drain_miner()
    tmpl_counts: Counter[str] = Counter()
    for ln in error_lines:
        res = miner.add_log_message(_strip_log_header(ln))
        tmpl_counts[res["template_mined"]] += 1

    class_counts: Counter[str] = Counter()
    for tmpl, cnt in tmpl_counts.most_common():
        cls_id = infer_cause_class(tmpl)
        if cls_id != "unknown":
            class_counts[cls_id] += cnt

    if not class_counts:
        return BaselinePrediction(
            method="B_rc_drain3_freq",
            top_cause_class="unknown",
            ranked_classes=["unknown"],
            confidence=0.30,
            abstained=True,
        )

    ranked = [cls_id for cls_id, _ in class_counts.most_common(3)]
    top_share = class_counts[ranked[0]] / max(1, len(error_lines))
    return BaselinePrediction(
        method="B_rc_drain3_freq",
        top_cause_class=ranked[0],
        ranked_classes=ranked,
        confidence=round(min(0.90, 0.45 + 0.45 * top_share), 2),
        abstained=False,
    )


def baseline_retrieval_only(
    raw_logs: str,
    retriever: Any | None = None,
    min_score: float = 0.005,
) -> BaselinePrediction:
    """Baseline 3: Assign the root-cause class of the nearest retrieved past incident(s)."""
    win = analyze_windows_with_drain3(raw_logs)
    query_lines = win["error_lines"] or [ln.strip() for ln in raw_logs.splitlines() if ln.strip()]
    query_text = " ".join(query_lines[:3])
    hits = _query_similar_incidents(query_text, retriever=retriever, top_k=5)

    ranked: list[str] = []
    top_score = 0.0
    for hit in hits:
        score = float(hit.get("score", hit.get("hybrid_score", 0.0)))
        if score < min_score:
            continue
        explicit_cls = str(hit.get("cause_class", "")).strip()
        cls_id = explicit_cls if explicit_cls else infer_cause_class(
            f"{hit.get('root_cause', '')} {hit.get('symptom', '')}"
        )
        if cls_id and cls_id != "unknown" and cls_id not in ranked:
            if not ranked:
                top_score = score
            ranked.append(cls_id)
        if len(ranked) >= 3:
            break

    if not ranked:
        return BaselinePrediction(
            method="B_rc_retrieval_only",
            top_cause_class="unknown",
            ranked_classes=["unknown"],
            confidence=0.25,
            abstained=True,
        )

    return BaselinePrediction(
        method="B_rc_retrieval_only",
        top_cause_class=ranked[0],
        ranked_classes=ranked,
        confidence=round(min(0.90, max(0.40, top_score * 25.0 if top_score < 0.1 else top_score)), 2),
        abstained=False,
    )


def _parse_llm_class_list(text: str, valid_classes: set[str]) -> list[str]:
    found: list[str] = []
    for tok in re.findall(r"[a-z_]+", text.lower()):
        if tok in valid_classes and tok not in found:
            found.append(tok)
    return found[:3]


def baseline_llm_only(
    raw_logs: str,
    cache: dict[str, str] | None = None,
    cache_key: str | None = None,
) -> BaselinePrediction:
    """Baseline 4: Zero-shot LLM classification directly from raw log lines."""
    valid_classes = load_valid_classes()
    raw_reply: str | None = None

    if cache is not None and cache_key and cache_key in cache:
        raw_reply = cache[cache_key]
    else:
        gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not gemini_key:
            return BaselinePrediction(
                method="B_rc_llm_only",
                top_cause_class="unknown",
                ranked_classes=["unknown"],
                confidence=0.0,
                abstained=True,
                status="SKIPPED_NO_LLM_KEY",
            )
        model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").removeprefix("models/")
        allowed_str = ", ".join(sorted(valid_classes))
        prompt = (
            "Classify the root cause of the following server log into up to 3 ranked classes "
            f"from this exact list: [{allowed_str}].\n"
            "Reply with comma-separated class IDs only (most likely first).\n\n"
            f"Log:\n{raw_logs[:3000]}"
        )
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model_name}:generateContent?key={gemini_key}"
        )
        resp = httpx.post(
            url,
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=25.0,
        )
        resp.raise_for_status()
        raw_reply = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        if cache is not None and cache_key:
            cache[cache_key] = raw_reply

    ranked = _parse_llm_class_list(raw_reply or "", valid_classes)
    if not ranked:
        ranked = ["unknown"]
    top_cls = ranked[0]
    abstained = top_cls == "unknown"
    return BaselinePrediction(
        method="B_rc_llm_only",
        top_cause_class=top_cls,
        ranked_classes=ranked,
        confidence=0.30 if abstained else 0.75,
        abstained=abstained,
        status="OK",
        details={"raw_reply": raw_reply},
    )
