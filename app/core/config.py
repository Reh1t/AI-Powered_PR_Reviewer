from pydantic_settings import SettingsConfigDict

from app.core.llm import LLMSettings


class Settings(LLMSettings):
    """The GitHub App and the database, on top of the model settings."""

    github_webhook_secret: str
    github_app_id: str
    github_app_private_key: str
    github_installation_id: str
    # Database Configuration
    database_url: str = "postgresql+asyncpg://postgres:password@localhost:5435/pr_reviewer"
    
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()
