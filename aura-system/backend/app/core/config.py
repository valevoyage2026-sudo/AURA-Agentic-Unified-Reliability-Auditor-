"""
AURA Core Settings and Configuration.
Loads environment variables safely via pydantic-settings.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict

def sqlalchemy_url(url: str) -> str:
    """SQLAlchemy reads a bare postgresql:// URL as the psycopg2 driver, but this project installs psycopg 3.
    DATABASE_URL stays a plain libpq URL (LangGraph's checkpointer needs that); only SQLAlchemy gets the driver."""
    for plain in ("postgresql://", "postgres://"):
        if url.startswith(plain):
            return "postgresql+psycopg://" + url[len(plain):]
    return url


class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "info"
    
    # Database Settings
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/appdb"
    
    # Qdrant Settings
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION: str = "aura_evidence"
    # Dense policy-segment index (Ollama embeddings + Qdrant); BM25 stays in process and is fused by RRF.
    DENSE_RETRIEVAL: bool = True
    QDRANT_SEGMENT_COLLECTION: str = "aura_policy_segments"
    EMBED_MODEL: str = "nomic-embed-text"
    RERANK_MODEL: str = ""  # e.g. BAAI/bge-reranker-base; empty = off (measure on the answer key before enabling)
    RERANK_TOP_N: int = 8
    DENSE_MIN_SCORE: float = 0.6  # lowest cosine similarity at which a dense-only hit is served
    

    # Redis Settings
    REDIS_URL: str = "redis://localhost:6379/0"
    
    # Ollama / LLM Settings
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen3:4b"
    DEFAULT_MODEL: str = "qwen3.5-9b-64k"
    
    # Pipeline Scoping
    MAX_ITERATIONS: int = 2

    # Uploads
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024
    UPLOAD_BATCH_WINDOW_SECONDS: float = 3.0   # quiet period to wait for more files before ingesting a batch
    UPLOAD_BATCH_MAX_WAIT_SECONDS: float = 15.0  # a batch is ingested at the latest after this long
    UPLOAD_BATCH_MAX_FILES: int = 50

    # Rate limits (requests per window). Per IP before sign-in, per user after.
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_LOGIN_PER_MINUTE: int = 10       # per IP
    RATE_LIMIT_REGISTER_PER_HOUR: int = 5       # per IP
    RATE_LIMIT_VERIFY_PER_MINUTE: int = 30      # per user: /v1/verify, /v1/verify/stream, document verification
    RATE_LIMIT_UPLOAD_PER_MINUTE: int = 60      # per user: policy uploads
    RATE_LIMIT_ADMIN_PER_HOUR: int = 30         # per user: adding members
    TRUST_PROXY_HEADERS: bool = False           # read X-Forwarded-For only when behind a proxy you control

    # Authentication
    AUTH_SECRET: str = ""  # required when ENVIRONMENT=production
    AUTH_TOKEN_TTL_MINUTES: int = 480
    ALLOW_DEMO_LOGIN: bool = False  # development only
    ORG_INVITE_CODE: str = ""  # required to create an organization; empty = open in development, closed in production

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
