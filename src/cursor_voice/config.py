from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

_ENV_BOOTSTRAPPED = False


def bootstrap_env(env_path: Path | None = None) -> Path | None:
    """Load .env into os.environ. Idempotent."""
    global _ENV_BOOTSTRAPPED
    if _ENV_BOOTSTRAPPED:
        return None

    from dotenv import find_dotenv, load_dotenv

    loaded_from: Path | None = None
    if env_path is not None:
        if env_path.is_file():
            load_dotenv(env_path, override=False)
            loaded_from = env_path
    else:
        discovered = find_dotenv(usecwd=True)
        if discovered:
            load_dotenv(discovered, override=False)
            loaded_from = Path(discovered)

    _ENV_BOOTSTRAPPED = True
    return loaded_from


def get_cursor_api_key() -> str:
    bootstrap_env()
    return os.environ.get("CURSOR_API_KEY", "").strip()


@dataclass
class PersonaConfig:
    enabled: bool = True
    akane_file: str = "prompts/voice_persona_akane.md"
    aoi_file: str = "prompts/voice_persona_aoi.md"
    default_file: str = "prompts/voice_persona_akane.md"
    max_spoken_chars: int = 120


@dataclass
class CursorConfig:
    model: str = "composer-2.5"
    workspace: str = "."
    setting_sources: list[str] = field(default_factory=lambda: ["project"])
    persona: PersonaConfig = field(default_factory=PersonaConfig)


@dataclass
class SttConfig:
    engine: str = "faster-whisper"
    model_size: str = "small"
    device: str = "auto"
    language: str = "ja"


@dataclass
class AivoiceConfig:
    editor_dir: str = r"C:\Program Files\AI\AIVoice\AIVoiceEditor"
    host_name: str | None = None
    voice_preset: str = "琴葉 茜"
    auto_start_host: bool = True
    master_control: dict[str, float] = field(
        default_factory=lambda: {
            "Volume": 1.0,
            "Speed": 1.0,
            "Pitch": 1.0,
            "PitchRange": 1.0,
        }
    )


@dataclass
class TtsConfig:
    engine: str = "aivoice"
    aivoice: AivoiceConfig = field(default_factory=AivoiceConfig)


@dataclass
class AudioConfig:
    input_mode: str = "push_to_talk"
    hotkey: str = "f9"
    sample_rate: int = 16000
    vad_silence_ms: int = 800


@dataclass
class OrchestratorConfig:
    stream_tts: bool = True
    max_chunk_chars: int = 80
    skip_tool_messages: bool = True
    keepalive_interval_sec: int = 300


@dataclass
class MemoryConfig:
    enabled: bool = True
    store_dir: str | None = None
    max_episodes: int = 3
    max_semantics: int = 5
    max_context_chars: int = 600
    consolidate_every_n_turns: int = 10
    half_life_days: float = 7.0
    decay_exponent: float = 1.1
    forget_threshold: float = 0.05
    retrieval_boost: float = 0.1


@dataclass
class AppConfig:
    cursor: CursorConfig = field(default_factory=CursorConfig)
    stt: SttConfig = field(default_factory=SttConfig)
    tts: TtsConfig = field(default_factory=TtsConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    orchestrator: OrchestratorConfig = field(default_factory=OrchestratorConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)

    @property
    def cursor_api_key(self) -> str:
        key = get_cursor_api_key()
        if not key:
            raise ValueError(
                "CURSOR_API_KEY is required. Set it in .env or the environment."
            )
        return key

    @property
    def workspace_path(self) -> Path:
        return Path(self.cursor.workspace).resolve()

    @property
    def aivoice_editor_dir(self) -> Path:
        override = os.environ.get("AIVOICE_EDITOR_DIR")
        if override:
            return Path(override)
        return Path(self.tts.aivoice.editor_dir)


def _merge_dict(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge_dict(result[key], value)
        else:
            result[key] = value
    return result


def load_config(path: Path | None = None) -> AppConfig:
    bootstrap_env()
    config_path = path or Path(os.environ.get("CURSOR_VOICE_CONFIG", "config.yaml"))
    data: dict[str, Any] = {}
    if config_path.exists():
        with config_path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

    cursor_data = data.get("cursor", {})
    persona_data = cursor_data.get("persona", {})
    cursor_fields = {k: v for k, v in cursor_data.items() if k != "persona"}

    return AppConfig(
        cursor=CursorConfig(
            **{
                **{
                    k: v
                    for k, v in CursorConfig().__dict__.items()
                    if k != "persona"
                },
                **cursor_fields,
            },
            persona=PersonaConfig(
                **{**PersonaConfig().__dict__, **persona_data}
            ),
        ),
        stt=SttConfig(**{**SttConfig().__dict__, **data.get("stt", {})}),
        tts=TtsConfig(
            engine=data.get("tts", {}).get("engine", "aivoice"),
            aivoice=AivoiceConfig(
                **{
                    **AivoiceConfig().__dict__,
                    **data.get("tts", {}).get("aivoice", {}),
                }
            ),
        ),
        audio=AudioConfig(**{**AudioConfig().__dict__, **data.get("audio", {})}),
        orchestrator=OrchestratorConfig(
            **{**OrchestratorConfig().__dict__, **data.get("orchestrator", {})}
        ),
        memory=MemoryConfig(
            **{**MemoryConfig().__dict__, **data.get("memory", {})}
        ),
    )
