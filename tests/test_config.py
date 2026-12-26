from typing import Optional

import pytest
from pydantic import ValidationError

from src.impact_analyzer.config import Settings


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch):
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


def load() -> Settings:
    return Settings(_env_file=None)


def test_only_password_is_required(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NEO4J_PASSWORD", "db-secret")

    settings = load()

    assert settings.neo4j_password.get_secret_value() == "db-secret"
    assert settings.llm_provider == "ollama"
    assert settings.llm_model


@pytest.mark.parametrize("value", [None, ""])
def test_missing_password_is_named(monkeypatch: pytest.MonkeyPatch, value: Optional[str]):
    monkeypatch.setenv("GOOGLE_API_KEY", "google-secret")
    if value:
        monkeypatch.setenv("NEO4J_PASSWORD", value)

    with pytest.raises(ValidationError) as error:
        load()

    assert "neo4j_password" in str(error.value)
    assert "google-secret" not in str(error.value)


def test_google_key_is_required_only_for_google(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NEO4J_PASSWORD", "db-secret")
    monkeypatch.setenv("LLM_PROVIDER", "google")

    with pytest.raises(ValidationError, match="GOOGLE_API_KEY") as error:
        load()
    assert "db-secret" not in str(error.value)

    monkeypatch.setenv("GOOGLE_API_KEY", "google-secret")
    assert load().llm_model.startswith("gemini")


def test_secrets_are_not_printed(monkeypatch: pytest.MonkeyPatch):
    for name in ("NEO4J_PASSWORD", "GOOGLE_API_KEY"):
        monkeypatch.setenv(name, "top-secret")

    settings = load()

    assert "top-secret" not in repr(settings) + str(settings) + settings.model_dump_json()
