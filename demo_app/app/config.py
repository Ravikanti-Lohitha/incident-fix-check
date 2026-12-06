import os

APP_VERSION = "v2.0"

# Database & connection pool settings
DB_PATH = os.getenv("DEMO_DB_PATH", "data/payments.db")
DB_CONNECT_TIMEOUT = float(os.getenv("DB_CONNECT_TIMEOUT", "2.0"))
POOL_SIZE = int(os.getenv("POOL_SIZE", "5"))
QUERY_DELAY_SEC = float(os.getenv("QUERY_DELAY_SEC", "0.05"))

# Harmless new setting
DEFAULT_CURRENCY = os.getenv("DEFAULT_CURRENCY", "INR")

# Logging
LOG_FILE = os.getenv("DEMO_LOG_FILE", "data/demo_app.log")