import os
from datetime import datetime, timedelta, timezone
from typing import Optional
# pyrefly: ignore[missing-import]
from dotenv import load_dotenv

# Load local environment variables if present
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), '.env'))

class Settings:
    PROJECT_NAME: str = "Vehicle Document Verification System (ANPR)"
    API_V1_STR: str = "/api/v1"
    
    # Database Settings (PostgreSQL default with automatic SQLite fallback)
    POSTGRES_USER: str = os.getenv("POSTGRES_USER", "postgres")
    POSTGRES_PASSWORD: str = os.getenv("POSTGRES_PASSWORD", "postgres")
    POSTGRES_SERVER: str = os.getenv("POSTGRES_SERVER", "localhost")
    POSTGRES_PORT: str = os.getenv("POSTGRES_PORT", "5432")
    POSTGRES_DB: str = os.getenv("POSTGRES_DB", "vehicle_db")
    
    # Full connection string
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_SERVER}:{POSTGRES_PORT}/{POSTGRES_DB}"
    )
    BACKEND_DIR: str = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
    SQLITE_FALLBACK_URL: str = f"sqlite:///{os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'vehicle_verification.db').replace(os.sep, '/')}"
    
    # Security
    SECRET_KEY: str = os.getenv("SECRET_KEY", "anpr-traffic-enforcement-super-secret-key-2026")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 12  # 12 hours for officer shift
    
    # SMS Gateway (Traccar Play Store app)
    TRACCAR_SMS_URL: str = os.getenv("TRACCAR_SMS_URL", "")
    TRACCAR_SMS_TOKEN: str = os.getenv("TRACCAR_SMS_TOKEN", "")

    # Storage
    RECEIPTS_DIR: str = os.path.join(os.path.dirname(os.path.dirname(__file__)), "storage", "receipts")
    EXPORTS_DIR: str = os.path.join(os.path.dirname(os.path.dirname(__file__)), "storage", "exports")

settings = Settings()

IST_TIMEZONE = timezone(timedelta(hours=5, minutes=30))


def format_ist_timestamp(dt: Optional[datetime], default: str = "") -> str:
    """Format a naive-UTC or timezone-aware datetime as IST (UTC+05:30)."""
    if dt is None:
        return default
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return utc_dt.astimezone(IST_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")
os.makedirs(settings.RECEIPTS_DIR, exist_ok=True)
os.makedirs(settings.EXPORTS_DIR, exist_ok=True)
