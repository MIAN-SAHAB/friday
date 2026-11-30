"""Typed configuration: config.yaml (base) overridden by .env / environment variables.

Precedence (highest first):
    1. process environment    FRIDAY_LLM__NUM_CTX=8192
    2. .env at the repo root
    3. config.yaml            (path overridable with FRIDAY_CONFIG)
    4. defaults in this file
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
# Where data, models and secrets live. The repo itself in development; the installed app sets
# FRIDAY_HOME (%LOCALAPPDATA%\Friday) so updates never touch downloaded models or your data.
HOME_ROOT = Path(os.environ.get("FRIDAY_HOME") or REPO_ROOT).resolve()


class _Section(BaseModel):
    model_config = {"extra": "forbid"}


class AssistantCfg(_Section):
    name: str = "Friday"
    user_name: str = ""
    timezone: str = "local"


class ServerCfg(_Section):
    host: str = "127.0.0.1"
    port: int = 8765
    log_level: str = "info"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )


class PathsCfg(_Section):
    data_dir: Path = Path("data")
    models_dir: Path = Path("models")
    secrets_dir: Path = Path("secrets")

    def resolve(self, p: Path) -> Path:
        return p if p.is_absolute() else HOME_ROOT / p

    @property
    def data(self) -> Path:
        return self.resolve(self.data_dir)

    @property
    def models(self) -> Path:
        return self.resolve(self.models_dir)

    @property
    def secrets(self) -> Path:
        return self.resolve(self.secrets_dir)


class LLMCfg(_Section):
    base_url: str = "http://127.0.0.1:11434"
    model: str = "qwen3:4b-q4_K_M"
    fallback_model: str = "phi4-mini"
    num_ctx: int = 6144
    temperature: float = 0.6
    think_mode: Literal["auto", "always", "never"] = "auto"
    keep_alive: str = "30m"
    request_timeout_s: float = 120
    # Signed in and the local AI (Ollama) isn't running: think with the cloud model (Gemini)
    # through the Friday account instead of not answering. false = strictly local.
    cloud_fallback: bool = True


class AgentCfg(_Section):
    max_tool_rounds: int = 4
    dev_max_tool_rounds: int = 40   # coding mode: a project needs many steps
    history_turns: int = 16
    session_idle_minutes: int = 30
    confirm_timeout_s: int = 60


class VramGuardCfg(_Section):
    enabled: bool = True
    total_budget_mb: int = 6144
    min_free_mb_before_call: int = 600
    reduced_num_ctx: int = 4096


class MemoryCfg(_Section):
    embed_model: str = "nomic-embed-text"
    embed_on_cpu: bool = True
    sqlite_file: str = "friday.db"
    chroma_dir: str = "chroma"
    top_k: int = 6
    extract_after_turns: int = 4


class ReflectionCfg(_Section):
    enabled: bool = True
    interval_minutes: int = 120
    daily_briefing_time: str = "08:00"
    suggestions: str = "some"   # often | some | off (a Friday account's answer overrides it)


class AudioCfg(_Section):
    enabled: bool = True             # microphone + speakers (voice pipeline)
    input_device: str | int | None = None
    output_device: str | int | None = None
    sample_rate: int = 16000
    push_to_talk_hotkey: str = "ctrl+alt+space"
    follow_up_seconds: float = 6.0   # after a spoken reply, listen this long without the wake word
    command_timeout_seconds: float = 8.0  # after "Friday" alone, wait this long for the request
    chimes: bool = True


class WakewordCfg(_Section):
    # auto: openWakeWord if a trained model exists (models/wakeword/friday.onnx), else
    # whisper_keyword (speech segments are transcribed and checked for "Friday").
    engine: Literal["auto", "openwakeword", "whisper_keyword", "none"] = "auto"
    model_path: Path = Path("models/wakeword/friday.onnx")
    threshold: float = 0.5
    threshold_while_speaking: float = 0.75


class VadCfg(_Section):
    engine: Literal["silero"] = "silero"
    threshold: float = 0.5
    min_silence_ms: int = 700
    min_speech_ms: int = 250
    max_utterance_s: int = 30


class SttCfg(_Section):
    engine: Literal["faster_whisper"] = "faster_whisper"
    model: str = "base.en"
    device: Literal["cpu"] = "cpu"   # the GPU belongs to the LLM
    compute_type: str = "int8"
    cpu_threads: int = 6
    beam_size: int = 1
    download_dir: Path = Path("models/stt")
    # Words the recogniser should expect (names, places, apps): fixes e.g. "Lahore" -> "the horde".
    hotwords: list[str] = Field(default_factory=lambda: ["YouTube", "Steam"])


class TtsCfg(_Section):
    enabled: bool = True
    speak_typed_replies: bool = False  # voice turns are always spoken; typed ones only if True
    engine: Literal["kokoro", "pocket", "chatterbox"] = "kokoro"
    kokoro: dict[str, Any] = Field(default_factory=lambda: {
        "voice": "af_heart", "speed": 1.0, "lang": "en-us",
        "model": "models/tts/kokoro-v1.0.onnx", "voices": "models/tts/voices-v1.0.bin"})
    pocket: dict[str, Any] = Field(default_factory=dict)
    chatterbox: dict[str, Any] = Field(default_factory=lambda: {"device": "cpu"})


class ToolsCfg(_Section):
    require_confirmation: list[str] = Field(default_factory=list)
    web_search: dict[str, Any] = Field(default_factory=dict)
    code_exec: dict[str, Any] = Field(default_factory=dict)
    # Extra always-trusted roots; normally empty: environments decide what Friday may touch.
    files: dict[str, Any] = Field(default_factory=lambda: {"roots": []})
    dev: dict[str, Any] = Field(default_factory=lambda: {"timeout_s": 600})
    notifications: dict[str, Any] = Field(default_factory=lambda: {"windows_toast": True})
    enabled_groups: list[str] = Field(
        default_factory=lambda: ["core", "tasks", "files", "system", "code", "calendar", "image",
                                 "dev"])


class AccountCfg(_Section):
    enabled: bool = True              # require a Friday account (always-online sign-in)
    cloud_url: str = "https://friday.hamzadaniyal.com"
    check_timeout_s: float = 10


class CalendarCfg(_Section):
    enabled: bool = True
    calendar_id: str = "primary"
    credentials_file: Path = Path("secrets/credentials.json")
    token_file: Path = Path("secrets/token.json")
    min_break_minutes: int = 10
    focus_block_minutes: int = 90
    work_start_hour: int = 9
    work_end_hour: int = 18


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FRIDAY_",
        env_nested_delimiter="__",
        env_file=HOME_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    assistant: AssistantCfg = AssistantCfg()
    server: ServerCfg = ServerCfg()
    paths: PathsCfg = PathsCfg()
    llm: LLMCfg = LLMCfg()
    agent: AgentCfg = AgentCfg()
    vram_guard: VramGuardCfg = VramGuardCfg()
    memory: MemoryCfg = MemoryCfg()
    reflection: ReflectionCfg = ReflectionCfg()
    audio: AudioCfg = AudioCfg()
    wakeword: WakewordCfg = WakewordCfg()
    vad: VadCfg = VadCfg()
    stt: SttCfg = SttCfg()
    tts: TtsCfg = TtsCfg()
    tools: ToolsCfg = ToolsCfg()
    calendar: CalendarCfg = CalendarCfg()
    account: AccountCfg = AccountCfg()

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # YAML is passed as init kwargs, so env/.env must rank above it.
        return env_settings, dotenv_settings, init_settings


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a YAML mapping at the top level")
    return data


def load_settings(config_path: Path | str | None = None) -> Settings:
    path = Path(config_path or os.environ.get("FRIDAY_CONFIG") or REPO_ROOT / "config.yaml")
    return Settings(**_read_yaml(path))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
