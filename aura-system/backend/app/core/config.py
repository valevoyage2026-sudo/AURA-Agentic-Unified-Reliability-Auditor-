"""
AURA Core Settings and Configuration.
Loads environment variables safely via pydantic-settings.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "info"
    
    # Database Settings
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/appdb"
    
    # Qdrant Settings
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION: str = "aura_evidence"
    

    # Redis Settings
    REDIS_URL: str = "redis://localhost:6379/0"
    
    # Ollama / LLM Settings
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen3.5-9b-64k"
    DEFAULT_MODEL: str = "qwen3.5-9b-64k"
    
    # Pipeline Scoping
    MAX_ITERATIONS: int = 2

    # Authentication
    AUTH_SECRET: str = ""  # required when ENVIRONMENT=production
    AUTH_TOKEN_TTL_MINUTES: int = 480
    ALLOW_DEMO_LOGIN: bool = False  # development only

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
