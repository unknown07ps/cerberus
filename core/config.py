from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    # Anthropic
    anthropic_api_key: str
    claude_model: str = "claude-sonnet-4-6"

    # GitHub
    github_token: Optional[str] = None
    github_webhook_secret: Optional[str] = None

    # Database
    postgres_url: str = "postgresql://cerberus:cerberus@localhost:5432/cerberus"
    redis_url: str = "redis://localhost:6379"

    # RAG
    chroma_persist_dir: str = "./chroma_db"
    embedding_model: str = "all-MiniLM-L6-v2"

    # App
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    log_level: str = "INFO"

    # Metrics
    metrics_port: int = 9090

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
