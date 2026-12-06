import logging
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from demo_app.app import config, db


def setup_logger() -> logging.Logger:
    os.makedirs(os.path.dirname(config.LOG_FILE), exist_ok=True)
    logger = logging.getLogger("demo_app")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.FileHandler(config.LOG_FILE, encoding="utf-8")
        formatter = logging.Formatter(
            f"%(asctime)s %(levelname)s [app={config.APP_VERSION}] %(message)s"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger


logger = setup_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    logger.info(
        f"Starting payment service version={config.APP_VERSION} "
        f"pool_size={db.EFFECTIVE_POOL_SIZE} db_connect_timeout={config.DB_CONNECT_TIMEOUT}"
    )
    yield
    logger.info(f"Shutting down payment service version={config.APP_VERSION}")


app = FastAPI(title="Demo Payment Service", version=config.APP_VERSION, lifespan=lifespan)


class PaymentRequest(BaseModel):
    user_id: str
    amount: float


@app.get("/health")
def health():
    return {"status": "ok", "version": config.APP_VERSION}


@app.get("/version")
def version():
    return {"version": config.APP_VERSION}


@app.post("/pay")
def pay(req: PaymentRequest):
    if req.amount <= 0:
        logger.warning(f"Rejected invalid payment amount={req.amount} user_id={req.user_id}")
        raise HTTPException(status_code=400, detail="Amount must be positive")
    try:
        payment_id = db.record_payment(req.user_id, req.amount)
        logger.info(f"Payment processed id={payment_id} user_id={req.user_id} amount={req.amount}")
        return {
            "payment_id": payment_id,
            "status": "SUCCESS",
            "currency": config.DEFAULT_CURRENCY,
            "version": config.APP_VERSION,
        }
    except TimeoutError as exc:
        logger.error(f"Payment failed user_id={req.user_id}: {exc}")
        raise HTTPException(status_code=503, detail=str(exc))