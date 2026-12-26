from typing import Literal, Optional

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_MODELS = {
    "ollama": "gemma3:4b",
    "google": "gemini-3.8-flash"
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_username: str = "neo4j"
    neo4j_password: SecretStr

    llm_provider: Literal["ollama", "google"] = "ollama"
    llm_model: str = ""
    ollama_base_url: str = "http://localhost:11434"
    google_api_key: Optional[SecretStr] = None

    @model_validator(mode="after")
    def _check_llm(self) -> "Settings":
        if self.llm_provider == "google" and self.google_api_key is None:
            raise ValueError("GOOGLE_API_KEY is required when LLM_PROVIDER=google")
        if not self.llm_model:
            self.llm_model = DEFAULT_MODELS[self.llm_provider]
        return self
