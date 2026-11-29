from pathlib import Path

import pytest
from pydantic import ValidationError

from friday.config import REPO_ROOT, load_settings


def test_repo_config_loads():
    s = load_settings(REPO_ROOT / "config.yaml")
    assert s.llm.model == "qwen3:4b-q4_K_M"  # hybrid build: thinking is switchable
    assert s.stt.device == "cpu"  # speech must stay off the GPU
    assert s.memory.embed_on_cpu is True
    assert s.paths.data == REPO_ROOT / "data"


def test_env_overrides_yaml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("llm:\n  num_ctx: 4096\n  model: phi4-mini\n", encoding="utf-8")
    monkeypatch.setenv("FRIDAY_LLM__NUM_CTX", "8192")
    s = load_settings(cfg)
    assert s.llm.num_ctx == 8192          # env wins
    assert s.llm.model == "phi4-mini"     # yaml kept where env is silent
    assert s.server.port == 8765          # default where both are silent


def test_unknown_key_rejected(tmp_path: Path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("llm:\n  num_cxt: 4096\n", encoding="utf-8")  # typo
    with pytest.raises(ValidationError):
        load_settings(cfg)


def test_missing_yaml_uses_defaults(tmp_path: Path):
    s = load_settings(tmp_path / "nope.yaml")
    assert s.assistant.name == "Friday"
