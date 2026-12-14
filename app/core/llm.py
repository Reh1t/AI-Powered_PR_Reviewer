from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMSettings(BaseSettings):
    """The model the agents call. Needs no GitHub App secrets, so a diff can be reviewed locally."""

    llm_api_key: str = "ollama"
    llm_model_name: str = "llama3.1-parallel"
    ollama_base_url: str = "http://localhost:11434/v1"

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )


llm = LLMSettings()
