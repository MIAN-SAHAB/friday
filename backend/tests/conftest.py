from pathlib import Path

import pytest

from friday.config import Settings, load_settings
from friday.memory.store import MemoryStore
from tests.fakes import FakeEmbedder, FakeLLM


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("FRIDAY_PATHS__DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FRIDAY_PATHS__MODELS_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("FRIDAY_PATHS__SECRETS_DIR", str(tmp_path / "secrets"))
    # Never the real Google sign-in: calendar files are resolved from the project root.
    monkeypatch.setenv("FRIDAY_CALENDAR__CREDENTIALS_FILE", str(tmp_path / "secrets" / "credentials.json"))
    monkeypatch.setenv("FRIDAY_CALENDAR__TOKEN_FILE", str(tmp_path / "secrets" / "token.json"))
    monkeypatch.setenv("FRIDAY_LLM__BASE_URL", "http://127.0.0.1:9")  # never a real Ollama
    monkeypatch.setenv("FRIDAY_VRAM_GUARD__ENABLED", "false")
    monkeypatch.setenv("FRIDAY_TOOLS__NOTIFICATIONS", '{"windows_toast": false}')  # no real toasts
    monkeypatch.setenv("FRIDAY_AUDIO__ENABLED", "false")  # never open the real mic/speakers
    monkeypatch.setenv("FRIDAY_ACCOUNT__ENABLED", "false")  # no account server in tests
    return load_settings(tmp_path / "none.yaml")


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def memory(settings: Settings, embedder: FakeEmbedder) -> MemoryStore:
    return MemoryStore(settings.paths.data, embedder)
