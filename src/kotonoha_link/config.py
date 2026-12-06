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
class DualAgentConfig:
    enabled: bool = False
    filler_enabled: bool = True
    thinking_max_chars: int = 4000


@dataclass
class ThinkingAgentConfig:
    model: str = "composer-2.5"
    setting_sources: list[str] = field(default_factory=lambda: ["project"])


@dataclass
class WorldModelAgentConfig:
    model: str = "composer-2.5"
    setting_sources: list[str] = field(default_factory=list)


@dataclass
class CursorConfig:
    model: str = "composer-2.5"
    workspace: str = "."
    setting_sources: list[str] = field(default_factory=lambda: ["project"])
    persona: PersonaConfig = field(default_factory=PersonaConfig)
    dual_agent: DualAgentConfig = field(default_factory=DualAgentConfig)
    thinking: ThinkingAgentConfig = field(default_factory=ThinkingAgentConfig)
    world_model: WorldModelAgentConfig = field(default_factory=WorldModelAgentConfig)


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


DEFAULT_PERCEPTION_PROMPT = (
    "この画像を日本語で簡潔に説明してください。"
    "写っている人物・物体・場所・画面内容・注目すべき変化に焦点を当ててください。"
)


@dataclass
class PerceptionOllamaConfig:
    host: str = "http://127.0.0.1:11434"
    model: str = "gemma4:e4b"
    timeout_sec: float = 60.0


@dataclass
class PerceptionCameraConfig:
    enabled: bool = True
    device_index: int = 0
    width: int = 640
    height: int = 480
    warmup_frames: int = 3


@dataclass
class PerceptionServerConfig:
    enabled: bool = False
    host: str = "0.0.0.0"
    port: int = 8765
    api_key: str | None = None


@dataclass
class PerceptionConfig:
    enabled: bool = False
    backend: str = "ollama"
    ollama: PerceptionOllamaConfig = field(default_factory=PerceptionOllamaConfig)
    prompt: str = DEFAULT_PERCEPTION_PROMPT
    max_context_chars: int = 400
    snapshot_ttl_sec: int = 30
    trigger: str = "on_demand"
    trigger_keywords: list[str] = field(
        default_factory=lambda: ["見て", "カメラ", "画面", "何が見える"]
    )
    hotkey: str = "f10"
    camera: PerceptionCameraConfig = field(default_factory=PerceptionCameraConfig)
    server: PerceptionServerConfig = field(default_factory=PerceptionServerConfig)


@dataclass
class AppConfig:
    cursor: CursorConfig = field(default_factory=CursorConfig)
    stt: SttConfig = field(default_factory=SttConfig)
    tts: TtsConfig = field(default_factory=TtsConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    orchestrator: OrchestratorConfig = field(default_factory=OrchestratorConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    perception: PerceptionConfig = field(default_factory=PerceptionConfig)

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
    config_path = path or Path(
        os.environ.get("KOTONOHA_LINK_CONFIG")
        or os.environ.get("CURSOR_VOICE_CONFIG", "config.yaml")
    )
    data: dict[str, Any] = {}
    if config_path.exists():
        with config_path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

    cursor_data = data.get("cursor", {})
    persona_data = cursor_data.get("persona", {})
    nested_keys = {"persona", "dual_agent", "thinking", "world_model"}
    cursor_fields = {k: v for k, v in cursor_data.items() if k not in nested_keys}
    thinking_data = cursor_data.get("thinking", {})
    if "model" in cursor_data and "model" not in thinking_data:
        thinking_data = {**thinking_data, "model": cursor_data["model"]}
    world_model_data = cursor_data.get("world_model", {})
    if "model" in cursor_data and "model" not in world_model_data:
        world_model_data = {**world_model_data, "model": cursor_data["model"]}

    return AppConfig(
        cursor=CursorConfig(
            **{
                **{
                    k: v
                    for k, v in CursorConfig().__dict__.items()
                    if k not in nested_keys
                },
                **cursor_fields,
            },
            persona=PersonaConfig(
                **{**PersonaConfig().__dict__, **persona_data}
            ),
            dual_agent=DualAgentConfig(
                **{**DualAgentConfig().__dict__, **cursor_data.get("dual_agent", {})}
            ),
            thinking=ThinkingAgentConfig(
                **{**ThinkingAgentConfig().__dict__, **thinking_data}
            ),
            world_model=WorldModelAgentConfig(
                **{**WorldModelAgentConfig().__dict__, **world_model_data}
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
        perception=_load_perception_config(data.get("perception", {})),
    )


def _load_perception_config(data: dict[str, Any]) -> PerceptionConfig:
    base = PerceptionConfig()
    nested = {"ollama", "camera", "server"}
    fields = {k: v for k, v in data.items() if k not in nested}
    return PerceptionConfig(
        **{**{k: v for k, v in base.__dict__.items() if k not in nested}, **fields},
        ollama=PerceptionOllamaConfig(
            **{**base.ollama.__dict__, **data.get("ollama", {})}
        ),
        camera=PerceptionCameraConfig(
            **{**base.camera.__dict__, **data.get("camera", {})}
        ),
        server=PerceptionServerConfig(
            **{**base.server.__dict__, **data.get("server", {})}
        ),
    )
