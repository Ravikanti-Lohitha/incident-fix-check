from fastapi import FastAPI

app = FastAPI(title="Incident Fix Checker API")


@app.get("/health")
def health():
    return {"status": "ok"}