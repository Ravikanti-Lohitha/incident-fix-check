import ast
import io
import subprocess
import zipfile
from dataclasses import dataclass, field


@dataclass
class FileSymbolDiff:
    file_path: str
    added_keys: set[str] = field(default_factory=set)
    removed_keys: set[str] = field(default_factory=set)
    modified_keys: set[str] = field(default_factory=set)
    added_functions: set[str] = field(default_factory=set)
    removed_functions: set[str] = field(default_factory=set)
    modified_functions: set[str] = field(default_factory=set)
    added_classes: set[str] = field(default_factory=set)
    removed_classes: set[str] = field(default_factory=set)
    modified_classes: set[str] = field(default_factory=set)
    added_routes: set[str] = field(default_factory=set)
    removed_routes: set[str] = field(default_factory=set)
    modified_routes: set[str] = field(default_factory=set)
    error: str | None = None


@dataclass
class VersionDiff:
    source_version: str
    target_version: str
    changed_files: list[str]
    file_diffs: dict[str, FileSymbolDiff]
    error: str | None = None


def _git_ref_exists(ref: str) -> bool:
    proc = subprocess.run(
        ["git", "rev-parse", "--verify", f"{ref}^{{commit}}"],
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0


def _git_changed_files(source_version: str, target_version: str) -> list[str]:
    if source_version == target_version:
        return []
    proc = subprocess.run(
        ["git", "diff", "--name-only", source_version, target_version, "--", "demo_app/app"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def _git_show_file(version: str, file_path: str) -> str | None:
    proc = subprocess.run(
        ["git", "show", f"{version}:{file_path}"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout


def _extract_classes_and_routes(source_code: str) -> tuple[dict[str, str], dict[str, str]]:
    """Return (classes, decorator_routes) mapped to normalized AST dumps."""
    if not source_code.strip():
        return {}, {}
    tree = ast.parse(source_code)
    classes: dict[str, str] = {}
    routes: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            classes[node.name] = ast.dump(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                    if dec.func.attr in {"get", "post", "put", "delete", "patch", "route", "api_route"}:
                        if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                            routes[dec.args[0].value] = ast.dump(node)
    return classes, routes


def _extract_python_symbols(source_code: str) -> tuple[dict[str, str], dict[str, str]]:
    """Return (top_level_assignments, functions) mapped to normalized AST dumps."""
    if not source_code.strip():
        return {}, {}

    tree = ast.parse(source_code)
    keys: dict[str, str] = {}
    functions: dict[str, str] = {}

    for node in tree.body:
        if isinstance(node, ast.Assign):
            val_dump = ast.dump(node.value)
            for target in node.targets:
                if isinstance(target, ast.Name):
                    keys[target.id] = val_dump
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            val_dump = ast.dump(node.value) if node.value is not None else "None"
            keys[node.target.id] = val_dump
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions[node.name] = ast.dump(node)

    return keys, functions


def compute_version_diff(source_version: str, target_version: str) -> VersionDiff:
    if not _git_ref_exists(source_version):
        return VersionDiff(
            source_version=source_version,
            target_version=target_version,
            changed_files=[],
            file_diffs={},
            error=f"Source Git tag/ref not found: {source_version}",
        )
    if not _git_ref_exists(target_version):
        return VersionDiff(
            source_version=source_version,
            target_version=target_version,
            changed_files=[],
            file_diffs={},
            error=f"Target Git tag/ref not found: {target_version}",
        )

    try:
        changed_files = _git_changed_files(source_version, target_version)
    except subprocess.CalledProcessError as exc:
        return VersionDiff(
            source_version=source_version,
            target_version=target_version,
            changed_files=[],
            file_diffs={},
            error=f"git diff failed: {exc.stderr.strip() or exc}",
        )

    file_diffs: dict[str, FileSymbolDiff] = {}

    for path in changed_files:
        if not path.endswith(".py"):
            file_diffs[path] = FileSymbolDiff(file_path=path)
            continue

        src_code = _git_show_file(source_version, path)
        tgt_code = _git_show_file(target_version, path)

        if src_code is None and tgt_code is None:
            file_diffs[path] = FileSymbolDiff(
                file_path=path,
                error=f"Could not read {path} in either {source_version} or {target_version}",
            )
            continue

        try:
            src_keys, src_funcs = _extract_python_symbols(src_code or "")
            tgt_keys, tgt_funcs = _extract_python_symbols(tgt_code or "")
            src_cls, src_rts = _extract_classes_and_routes(src_code or "")
            tgt_cls, tgt_rts = _extract_classes_and_routes(tgt_code or "")
        except SyntaxError as exc:
            file_diffs[path] = FileSymbolDiff(
                file_path=path,
                error=f"AST parse error in {path}: {exc}",
            )
            continue

        fdiff = FileSymbolDiff(
            file_path=path,
            added_keys=set(tgt_keys) - set(src_keys),
            removed_keys=set(src_keys) - set(tgt_keys),
            modified_keys={k for k in (set(src_keys) & set(tgt_keys)) if src_keys[k] != tgt_keys[k]},
            added_functions=set(tgt_funcs) - set(src_funcs),
            removed_functions=set(src_funcs) - set(tgt_funcs),
            modified_functions={fn for fn in (set(src_funcs) & set(tgt_funcs)) if src_funcs[fn] != tgt_funcs[fn]},
            added_classes=set(tgt_cls) - set(src_cls),
            removed_classes=set(src_cls) - set(tgt_cls),
            modified_classes={c for c in (set(src_cls) & set(tgt_cls)) if src_cls[c] != tgt_cls[c]},
            added_routes=set(tgt_rts) - set(src_rts),
            removed_routes=set(src_rts) - set(tgt_rts),
            modified_routes={r for r in (set(src_rts) & set(tgt_rts)) if src_rts[r] != tgt_rts[r]},
        )
        file_diffs[path] = fdiff

    return VersionDiff(
        source_version=source_version,
        target_version=target_version,
        changed_files=changed_files,
        file_diffs=file_diffs,
    )


def _read_py_files_from_zip(zip_bytes: bytes) -> dict[str, str]:
    """Read all .py files from a zip archive, normalizing paths."""
    files: dict[str, str] = {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for name in zf.namelist():
            if name.endswith(".py") and not name.startswith("__MACOSX"):
                clean = name.lstrip("./")
                files[clean] = zf.read(name).decode("utf-8", errors="replace")
    return files


def compute_zip_diff(
    old_zip_bytes: bytes,
    new_zip_bytes: bytes,
    source_version: str = "uploaded-old",
    target_version: str = "uploaded-new",
) -> VersionDiff:
    """Compare two uploaded Python app .zip archives at the AST symbol level."""
    old_files = _read_py_files_from_zip(old_zip_bytes)
    new_files = _read_py_files_from_zip(new_zip_bytes)

    all_paths = sorted(set(old_files) | set(new_files))
    changed_files: list[str] = []
    file_diffs: dict[str, FileSymbolDiff] = {}

    for path in all_paths:
        src_code = old_files.get(path, "")
        tgt_code = new_files.get(path, "")
        if src_code == tgt_code:
            continue

        changed_files.append(path)
        src_keys, src_funcs = _extract_python_symbols(src_code)
        tgt_keys, tgt_funcs = _extract_python_symbols(tgt_code)

        file_diffs[path] = FileSymbolDiff(
            file_path=path,
            added_keys=set(tgt_keys) - set(src_keys),
            removed_keys=set(src_keys) - set(tgt_keys),
            modified_keys={
                k for k in (set(src_keys) & set(tgt_keys)) if src_keys[k] != tgt_keys[k]
            },
            added_functions=set(tgt_funcs) - set(src_funcs),
            removed_functions=set(src_funcs) - set(tgt_funcs),
            modified_functions={
                fn for fn in (set(src_funcs) & set(tgt_funcs)) if src_funcs[fn] != tgt_funcs[fn]
            },
        )

    return VersionDiff(
        source_version=source_version,
        target_version=target_version,
        changed_files=changed_files,
        file_diffs=file_diffs,
    )


def find_missing_target_symbols(target_version: str, fix_dependencies: list[str]) -> tuple[list[str], str | None]:
    """Check whether declared dependencies exist in target_version (post-error-analysis check)."""
    if target_version in ("uploaded-old", "uploaded-new"):
        return [], None
    if not _git_ref_exists(target_version):
        return [], f"Target Git tag/ref not found: {target_version}"

    cache: dict[str, tuple[dict, dict, dict, dict] | None] = {}
    missing: list[str] = []
    for dep in fix_dependencies:
        kind_and_sym, _, file_path = dep.partition("@")
        kind, _, symbol = kind_and_sym.partition(":")
        kind, symbol, file_path = kind.strip(), symbol.strip(), file_path.strip()
        if not file_path or not symbol:
            continue
        if file_path not in cache:
            code = _git_show_file(target_version, file_path)
            if code is None:
                cache[file_path] = None
            else:
                k, f = _extract_python_symbols(code)
                c, r = _extract_classes_and_routes(code)
                cache[file_path] = (k, f, c, r)
        parsed = cache[file_path]
        if parsed is None:
            missing.append(f"File '{file_path}' does not exist in {target_version}")
            continue
        keys, funcs, classes, routes = parsed
        exists = (
            (kind == "config_key" and symbol in keys)
            or (kind == "function" and symbol in funcs)
            or (kind == "class" and symbol in classes)
            or (kind == "route" and symbol in routes)
        )
        if not exists:
            missing.append(f"{kind} '{symbol}' does not exist in {file_path} at {target_version}")
    return missing, None


if __name__ == "__main__":
    diff = compute_version_diff("v1.0", "v2.0")
    print(f"Diff {diff.source_version} -> {diff.target_version}:")
    for path, fd in diff.file_diffs.items():
        print(f"  {path}:")
        if fd.added_keys:
            print(f"    + keys: {sorted(fd.added_keys)}")
        if fd.removed_keys:
            print(f"    - keys: {sorted(fd.removed_keys)}")
        if fd.modified_keys:
            print(f"    ~ keys: {sorted(fd.modified_keys)}")
        if fd.modified_functions:
            print(f"    ~ funcs: {sorted(fd.modified_functions)}")