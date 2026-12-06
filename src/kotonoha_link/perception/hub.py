from __future__ import annotations

import logging
from datetime import datetime, timedelta

from kotonoha_link.config import AppConfig, PerceptionConfig
from kotonoha_link.perception.models import PerceptionFrame, PerceptionSnapshot
from kotonoha_link.perception.sources.buffer import BufferFrameSource
from kotonoha_link.perception.sources.usb_camera import UsbCameraSource
from kotonoha_link.perception.trigger import should_capture

logger = logging.getLogger(__name__)

DEFAULT_PROMPT = (
    "この画像を日本語で簡潔に説明してください。"
    "写っている人物・物体・場所・画面内容・注目すべき変化に焦点を当ててください。"
)


class PerceptionHub:
    """Facade: sources, Gemma analysis, snapshot cache."""

    def __init__(self, config: AppConfig) -> None:
        from kotonoha_link.perception.backends.ollama_gemma import OllamaGemmaBackend

        self.config = config
        self.settings: PerceptionConfig = config.perception
        self.buffer = BufferFrameSource(source_id="buffer:remote")
        self._usb: UsbCameraSource | None = None
        if self.settings.camera.enabled:
            self._usb = UsbCameraSource(
                device_index=self.settings.camera.device_index,
                width=self.settings.camera.width,
                height=self.settings.camera.height,
                warmup_frames=self.settings.camera.warmup_frames,
            )
        self._backend = OllamaGemmaBackend(
            host=self.settings.ollama.host,
            model=self.settings.ollama.model,
            timeout_sec=self.settings.ollama.timeout_sec,
        )
        self._snapshot: PerceptionSnapshot | None = None
        self._hotkey_armed = False

    @property
    def buffer_source(self) -> BufferFrameSource:
        return self.buffer

    def arm_hotkey(self) -> None:
        self._hotkey_armed = True

    def disarm_hotkey(self) -> None:
        self._hotkey_armed = False

    def latest_snapshot(self) -> PerceptionSnapshot | None:
        return self._snapshot

    def format_context(self, snapshot: PerceptionSnapshot | None = None) -> str:
        snap = snapshot or self._snapshot
        if snap is None:
            return ""
        return snap.to_context(max_chars=self.settings.max_context_chars)

    def maybe_refresh(
        self,
        user_text: str,
        *,
        hotkey_armed: bool | None = None,
        now: datetime | None = None,
    ) -> PerceptionSnapshot | None:
        if not self.settings.enabled:
            return self._snapshot if self._is_fresh(now) else None

        armed = hotkey_armed if hotkey_armed is not None else self._hotkey_armed
        if not should_capture(
            user_text,
            trigger=self.settings.trigger,
            keywords=self.settings.trigger_keywords,
            hotkey_armed=armed,
        ):
            if self._is_fresh(now):
                return self._snapshot
            return None

        if armed:
            self._hotkey_armed = False

        return self.capture_and_analyze()

    def capture_and_analyze(self) -> PerceptionSnapshot:
        frame = self._capture_frame()
        prompt = self.settings.prompt or DEFAULT_PROMPT
        description = self._backend.analyze(frame, prompt)
        self._snapshot = PerceptionSnapshot(
            frame_id=frame.frame_id,
            description=description,
            captured_at=frame.captured_at,
            source_id=frame.source_id,
            model=self._backend.model,
            prompt_used=prompt,
        )
        logger.info(
            "Perception snapshot from %s (%d chars)",
            frame.source_id,
            len(description),
        )
        return self._snapshot

    def analyze_buffer_frame(self) -> PerceptionSnapshot:
        frame = self.buffer.capture()
        prompt = self.settings.prompt or DEFAULT_PROMPT
        description = self._backend.analyze(frame, prompt)
        self._snapshot = PerceptionSnapshot(
            frame_id=frame.frame_id,
            description=description,
            captured_at=frame.captured_at,
            source_id=frame.source_id,
            model=self._backend.model,
            prompt_used=prompt,
        )
        return self._snapshot

    def _capture_frame(self) -> PerceptionFrame:
        buffered = self.buffer.peek()
        if buffered is not None:
            return buffered
        if self._usb is not None:
            return self._usb.capture()
        raise RuntimeError("No perception source available (camera disabled, buffer empty)")

    def _is_fresh(self, now: datetime | None = None) -> bool:
        if self._snapshot is None:
            return False
        now = now or datetime.now()
        ttl = timedelta(seconds=self.settings.snapshot_ttl_sec)
        return now - self._snapshot.captured_at <= ttl


def create_hub(config: AppConfig) -> PerceptionHub | None:
    if not config.perception.enabled:
        return None
    return PerceptionHub(config)
