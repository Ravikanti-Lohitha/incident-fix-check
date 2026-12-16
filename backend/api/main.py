import base64
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.src.change_diff import compute_zip_diff
from backend.src.gate import evaluate_fix_compatibility
from backend.src.pipeline import analyze_incident

app = FastAPI(title="incident-fix-check API", version="0.1.0")
FRONTEND_INDEX = Path(__file__).resolve().parents[2] / "frontend" / "index.html"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


class AnalyzeRequest(BaseModel):
    raw_logs: str = Field(..., min_length=1, description="Raw application log lines")
    target_version: str | None = Field(
        default=None, description="Optional target version override (e.g. 'v2.0')"
    )
    top_k: int = Field(default=3, ge=1, le=10)
    mode: str = Field(default="hybrid", pattern="^(bm25|vector|hybrid)$")


class UploadAnalyzeRequest(BaseModel):
    old_zip_b64: str = Field(..., min_length=1)
    new_zip_b64: str = Field(..., min_length=1)
    fix_dependencies: list[str] = Field(default_factory=list)


@app.get("/")
def index():
    return FileResponse(FRONTEND_INDEX)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/analyze")
def analyze(req: AnalyzeRequest) -> dict:
    return analyze_incident(
        raw_logs=req.raw_logs,
        target_version=req.target_version,
        top_k=req.top_k,
        mode=req.mode,
    )


@app.post("/analyze-upload")
def analyze_upload(req: UploadAnalyzeRequest) -> dict:
    max_b64_len = (MAX_UPLOAD_BYTES * 4) // 3 + 16
    if len(req.old_zip_b64) > max_b64_len or len(req.new_zip_b64) > max_b64_len:
        raise HTTPException(status_code=413, detail="Uploaded zip exceeds 5 MB limit.")
    try:
        old_bytes = base64.b64decode(req.old_zip_b64)
        new_bytes = base64.b64decode(req.new_zip_b64)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid zip upload: {exc}")
    if len(old_bytes) > MAX_UPLOAD_BYTES or len(new_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded zip exceeds 5 MB limit.")
    try:
        diff = compute_zip_diff(old_bytes, new_bytes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid zip upload: {exc}")

    serialized_diff = {
        path: {
            "added_keys": sorted(fd.added_keys),
            "removed_keys": sorted(fd.removed_keys),
            "modified_keys": sorted(fd.modified_keys),
            "added_functions": sorted(fd.added_functions),
            "removed_functions": sorted(fd.removed_functions),
            "modified_functions": sorted(fd.modified_functions),
        }
        for path, fd in diff.file_diffs.items()
    }

    gate_result = None
    if req.fix_dependencies:
        gate = evaluate_fix_compatibility(
            source_version="uploaded-old",
            target_version="uploaded-new",
            fix_dependencies=req.fix_dependencies,
            diff=diff,
        )
        gate_result = {
            "verdict": gate.verdict,
            "reason": gate.reason,
            "checked_dependencies": gate.checked_dependencies,
        }

    return {
        "changed_files": diff.changed_files,
        "symbol_diff": serialized_diff,
        "gate_result": gate_result,
    }