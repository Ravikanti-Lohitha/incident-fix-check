# Demo App Changelog

## v2.0
- **Breaking:** Renamed `DB_TIMEOUT` to `DB_CONNECT_TIMEOUT` in `demo_app/app/config.py`.
- **Tricky:** Added `MAX_POOL_CAP = 8` in `demo_app/app/db.py`, capping `POOL_SIZE`.
- **Harmless:** Added `DEFAULT_CURRENCY = "INR"` to `config.py` and `/pay` responses.

## v1.0
- Initial FastAPI + SQLite payment service with simulated connection pool and `[app=v1.0]` logging.