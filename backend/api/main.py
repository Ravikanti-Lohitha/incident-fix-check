from fastapi import FastAPI
from pydantic import BaseModel, Field

from backend.src.pipeline import analyze_incident

app = FastAPI(title="incident-fix-check API", version="0.1.0")


class AnalyzeRequest(BaseModel):
    raw_logs: str = Field(..., min_length=1, description="Raw application log lines")
    target_version: str | None = Field(
        default=None, description="Optional target version override (e.g. 'v2.0')"
    )
    top_k: int = Field(default=3, ge=1, le=10)
    mode: str = Field(default="hybrid", pattern="^(bm25|vector|hybrid)$")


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