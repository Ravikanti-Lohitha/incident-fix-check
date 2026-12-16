from dataclasses import dataclass, field

from backend.src.change_diff import VersionDiff, compute_version_diff, find_missing_target_symbols


@dataclass
class GateResult:
    verdict: str  # "VALID" | "NEEDS_REVIEW" | "OBSOLETE"
    reason: str
    source_version: str
    target_version: str
    checked_dependencies: list[str] = field(default_factory=list)
    triggered_changes: list[str] = field(default_factory=list)


def _parse_dependency(dep: str) -> tuple[str, str, str]:
    """Parse 'kind:symbol@path' into (kind, symbol, path)."""
    kind_and_sym, _, file_path = dep.partition("@")
    kind, _, symbol = kind_and_sym.partition(":")
    return kind.strip(), symbol.strip(), file_path.strip()


def evaluate_fix_compatibility(
    source_version: str,
    target_version: str,
    fix_dependencies: list[str],
    diff: VersionDiff | None = None,
    verify_target_symbols: bool = False,
) -> GateResult:
    if verify_target_symbols and fix_dependencies:
        missing, err = find_missing_target_symbols(target_version, fix_dependencies)
        if err:
            return GateResult(verdict="NEEDS_REVIEW", reason=err, source_version=source_version, target_version=target_version, checked_dependencies=list(fix_dependencies))
        if missing:
            return GateResult(verdict="OBSOLETE", reason="; ".join(missing), source_version=source_version, target_version=target_version, checked_dependencies=list(fix_dependencies), triggered_changes=missing)

    if source_version == target_version:
        return GateResult(
            verdict="VALID",
            reason=f"Source and target versions match ({target_version}); no version drift.",
            source_version=source_version,
            target_version=target_version,
            checked_dependencies=list(fix_dependencies),
        )

    if not fix_dependencies:
        return GateResult(
            verdict="NEEDS_REVIEW",
            reason="No fix dependencies declared; cannot verify compatibility.",
            source_version=source_version,
            target_version=target_version,
            checked_dependencies=[],
        )

    if diff is None:
        diff = compute_version_diff(source_version, target_version)

    if diff.error:
        return GateResult(
            verdict="NEEDS_REVIEW",
            reason=f"Version diff failed: {diff.error}",
            source_version=source_version,
            target_version=target_version,
            checked_dependencies=list(fix_dependencies),
        )

    obsolete_reasons: list[str] = []
    review_reasons: list[str] = []

    for dep in fix_dependencies:
        kind, symbol, file_path = _parse_dependency(dep)
        fdiff = diff.file_diffs.get(file_path)
        if fdiff is None:
            continue
        if fdiff.error:
            review_reasons.append(f"AST diff error in {file_path}: {fdiff.error}")
            continue

        if kind == "config_key":
            if symbol in fdiff.removed_keys:
                obsolete_reasons.append(
                    f"Config key '{symbol}' was removed from {file_path} in {target_version}"
                )
            elif symbol in fdiff.modified_keys:
                review_reasons.append(
                    f"Config key '{symbol}' was modified in {file_path} in {target_version}"
                )
        elif kind == "function":
            if symbol in fdiff.removed_functions:
                obsolete_reasons.append(
                    f"Function '{symbol}' was removed from {file_path} in {target_version}"
                )
            elif symbol in fdiff.modified_functions:
                review_reasons.append(
                    f"Function '{symbol}' was modified in {file_path} in {target_version}"
                )
        elif kind == "class":
            if symbol in fdiff.removed_classes:
                obsolete_reasons.append(f"Class '{symbol}' was removed from {file_path} in {target_version}")
            elif symbol in fdiff.modified_classes:
                review_reasons.append(f"Class '{symbol}' was modified in {file_path} in {target_version}")
        elif kind == "route":
            if symbol in fdiff.removed_routes:
                obsolete_reasons.append(f"Route '{symbol}' was removed from {file_path} in {target_version}")
            elif symbol in fdiff.modified_routes:
                review_reasons.append(f"Route '{symbol}' was modified in {file_path} in {target_version}")
        else:
            review_reasons.append(
                f"Unsupported dependency '{dep}' in modified file {file_path} in {target_version}"
            )

    if obsolete_reasons:
        return GateResult(
            verdict="OBSOLETE",
            reason="; ".join(obsolete_reasons),
            source_version=source_version,
            target_version=target_version,
            checked_dependencies=list(fix_dependencies),
            triggered_changes=obsolete_reasons + review_reasons,
        )

    if review_reasons:
        return GateResult(
            verdict="NEEDS_REVIEW",
            reason="; ".join(review_reasons),
            source_version=source_version,
            target_version=target_version,
            checked_dependencies=list(fix_dependencies),
            triggered_changes=review_reasons,
        )

    return GateResult(
        verdict="VALID",
        reason=(
            f"All {len(fix_dependencies)} fix dependencies are unchanged between "
            f"{source_version} and {target_version}."
        ),
        source_version=source_version,
        target_version=target_version,
        checked_dependencies=list(fix_dependencies),
    )


if __name__ == "__main__":
    samples = [
        ("INC-001 (DB_TIMEOUT)", "v1.0", "v2.0", ["config_key:DB_TIMEOUT@demo_app/app/config.py"]),
        (
            "INC-002 (POOL_SIZE + record_payment)",
            "v1.0",
            "v2.0",
            [
                "config_key:POOL_SIZE@demo_app/app/config.py",
                "function:record_payment@demo_app/app/db.py",
            ],
        ),
        (
            "INC-007 (DB_PATH only)",
            "v1.0",
            "v2.0",
            ["config_key:DB_PATH@demo_app/app/config.py"],
        ),
    ]
    for label, src, tgt, deps in samples:
        res = evaluate_fix_compatibility(src, tgt, deps)
        print(f"{label} [{src} -> {tgt}]: {res.verdict} | {res.reason}")