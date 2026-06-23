"""
DEAC Platform — Configuration
All settings loaded from environment variables or .env file.
Zero hardcoding of URLs, credentials, model names, or report identifiers.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("backend/.env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ─────────────────────────────────────────────────────────
    APP_NAME: str = "DEAC Platform"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    ENVIRONMENT: str = "development"  # development | staging | production

    # ── API Connector ────────────────────────────────────────────────────────
    DASHBOARD_API_BASE_URL: str = "http://localhost:8001"  # mock-api (local dev)
    DASHBOARD_API_TIMEOUT: int = 180
    DASHBOARD_API_MAX_RETRIES: int = 3
    DASHBOARD_API_RETRY_DELAY: float = 1.0

    # ── RIL Oracle APIs (production) ─────────────────────────────────────────
    USE_MOCK_API: bool = True   # set False in production to use real RIL APIs
    RIL_MENU_API_URL: str = "https://apigwhcdev.ril.com/CentralRWorks_NC_CommonService/1.0.0/api/CommonService/GetMenuDetails"
    RIL_REPORT_API_URL: str = "https://apigwhcdev.ril.com/CentralRWorks_NC_CommonService/1.0.0/api/CommonService/GetReportDetails"
    RIL_API_BEARER_TOKEN: str = ""  # set in .env; auto-refreshed via SSO

    # ── SSO Auto-refresh ─────────────────────────────────────────────────────
    RIL_SSO_FETCH_TOKEN_URL: str = "https://ssodev.ril.com/gentoken/fetchToken"
    RIL_SSO_APPLICATION_CODE: str = "RPMG~CRW"
    RIL_SSO_MYSSO_COOKIE: str = ""   # long-lived SSO session cookie; set once in .env
    RIL_SSO_SID_COOKIE: str = ""     # CU_NJ_Mysso_DEV.sid value (optional)
    RIL_REFRESH_TOKEN: str = ""      # updated automatically after each SSO call

    # ── Pagination ───────────────────────────────────────────────────────────
    DEFAULT_PAGE_SIZE: int = 100
    MAX_ROWS_WARNING_THRESHOLD: int = 10000  # log a warning above this row count

    # ── LLM / Ollama ─────────────────────────────────────────────────────────
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    LLM_MODEL: str = "qwen3:14b"            # heavy model — used for summaries
    LLM_FAST_MODEL: str = "gemma3:4b"       # fast model — used for query plans
    EMBEDDING_MODEL: str = "nomic-embed-text"
    LLM_TEMPERATURE: float = 0.1          # low temp for structured output
    LLM_MAX_TOKENS: int = 2048
    LLM_CONTEXT_MESSAGES: int = 10        # last N messages injected as context
    LLM_STREAM: bool = True

    # ── Qdrant ───────────────────────────────────────────────────────────────
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_API_KEY: str = ""              # empty = no auth (local dev)
    QDRANT_STORAGE_PATH: str = "./qdrant_storage"  # used when server is unavailable
    QDRANT_COLLECTION_GLOSSARY: str = "business_glossary"
    QDRANT_COLLECTION_REPORTS: str = "report_descriptions"
    QDRANT_COLLECTION_QUERIES: str = "user_queries"
    QDRANT_VECTOR_SIZE: int = 768         # nomic-embed-text dimension

    # ── SQLite ────────────────────────────────────────────────────────────────
    SQLITE_DB_PATH: str = "./data/deac.db"
    METADATA_CACHE_TTL_SECONDS: int = 3600        # 1 hour
    NAVIGATION_CACHE_TTL_SECONDS: int = 1800      # 30 minutes
    SESSION_TTL_SECONDS: int = 28800              # 8 hours

    # ── Analytics Engine ─────────────────────────────────────────────────────
    DUCKDB_THREADS: int = 4
    DUCKDB_MEMORY_LIMIT: str = "2GB"

    # ── Security ─────────────────────────────────────────────────────────────
    JWT_SECRET_KEY: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    JWT_REFRESH_TOKEN_EXPIRE_HOURS: int = 8
    ALLOWED_ORIGINS: list[str] = ["http://localhost:3000"]

    # ── Export ────────────────────────────────────────────────────────────────
    EXPORT_OUTPUT_DIR: str = "./exports"
    EXPORT_MAX_ROWS_IN_DOC: int = 1000    # cap rows written to PDF/DOCX

    # ── Monitoring ────────────────────────────────────────────────────────────
    PROMETHEUS_ENABLED: bool = True
    PROMETHEUS_PORT: int = 9090


@lru_cache
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()
