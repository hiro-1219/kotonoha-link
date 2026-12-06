from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)


class AivoiceError(Exception):
    pass


class AivoiceTTS:
    """A.I.VOICE Editor API client via pythonnet."""

    def __init__(
        self,
        editor_dir: Path,
        voice_preset: str,
        *,
        host_name: str | None = None,
        auto_start_host: bool = True,
        master_control: dict[str, float] | None = None,
    ) -> None:
        self.editor_dir = Path(editor_dir)
        self.voice_preset = voice_preset
        self.host_name = host_name
        self.auto_start_host = auto_start_host
        self.master_control = master_control or {}
        self._tts_control = None
        self._host_status = None
        self._connected = False
        self._lock = threading.Lock()
        self._stop_requested = False
        self._last_activity = time.monotonic()

    def _ensure_api(self) -> None:
        if self._tts_control is not None:
            return

        dll_path = self.editor_dir / "AI.Talk.Editor.Api.dll"
        if not dll_path.is_file():
            raise AivoiceError(
                f"A.I.VOICE Editor API not found: {dll_path}. "
                "Install A.I.VOICE Editor or set aivoice.editor_dir."
            )

        import clr

        clr.AddReference(str(dll_path))
        from AI.Talk.Editor.Api import HostStatus, TextEditMode, TtsControl

        self._host_status = HostStatus
        self._text_edit_mode = TextEditMode
        self._tts_control = TtsControl()

    def connect(self) -> None:
        with self._lock:
            self._ensure_api()
            tts = self._tts_control
            host_status = self._host_status

            host_names = list(tts.GetAvailableHostNames())
            if not host_names:
                raise AivoiceError("No A.I.VOICE host programs available.")

            host = self.host_name or host_names[0]
            tts.Initialize(host)

            status = tts.Status
            if self.auto_start_host and status == host_status.NotRunning:
                logger.info("Starting A.I.VOICE Editor host...")
                tts.StartHost()
                for _ in range(60):
                    time.sleep(1)
                    status = tts.Status
                    if status != host_status.NotRunning:
                        break
                else:
                    raise AivoiceError(
                        "A.I.VOICE Editor did not start in time. Launch it manually and retry."
                    )

            last_error: Exception | None = None
            for attempt in range(5):
                try:
                    tts.Connect()
                    break
                except Exception as exc:
                    last_error = exc
                    logger.warning("Connect attempt %s failed: %s", attempt + 1, exc)
                    time.sleep(1)
            else:
                raise AivoiceError(
                    "Failed to connect to A.I.VOICE Editor. "
                    "Launch A.I.VOICE Editor manually and retry."
                ) from last_error

            self._apply_master_control()
            self._ensure_text_mode()
            self._set_voice_preset(self.voice_preset)
            self._connected = True
            self._touch()
            logger.info("Connected to A.I.VOICE host %s (v%s)", host, tts.Version)

    def disconnect(self) -> None:
        with self._lock:
            if not self._connected or self._tts_control is None:
                return
            try:
                self._tts_control.Disconnect()
            except Exception as exc:
                logger.warning("Disconnect failed: %s", exc)
            finally:
                self._connected = False

    def health_check(self) -> bool:
        try:
            self._ensure_api()
            dll_ok = (self.editor_dir / "AI.Talk.Editor.Api.dll").is_file()
            if not dll_ok:
                return False
            if not self._connected:
                return True
            _ = self._tts_control.Status
            return True
        except Exception:
            return False

    def synthesis_check(self) -> int:
        """Return estimated play time in ms for a test phrase (0 = broken)."""
        with self._lock:
            self._ensure_connected()
            self._ensure_text_mode()
            self._tts_control.Text = "テスト"
            return int(self._tts_control.GetPlayTime())

    def list_voices(self) -> list[str]:
        with self._lock:
            self._ensure_connected()
            return list(self._tts_control.VoicePresetNames)

    def set_voice(self, preset_name: str) -> None:
        with self._lock:
            self._ensure_connected()
            self._set_voice_preset(preset_name)
            self.voice_preset = preset_name

    def speak(self, text: str) -> None:
        cleaned = text.strip()
        if not cleaned:
            return

        with self._lock:
            self._ensure_connected()
            self._stop_requested = False
            tts = self._tts_control
            self._ensure_text_mode()
            tts.Text = cleaned
            play_ms = int(tts.GetPlayTime())
            if play_ms <= 0:
                play_ms = max(2000, len(cleaned) * 120)
                logger.warning(
                    "GetPlayTime returned 0; using estimated duration %sms", play_ms
                )
            tts.Play()
            self._touch()

        deadline = time.monotonic() + (play_ms + 800) / 1000
        while time.monotonic() < deadline:
            if self._stop_requested:
                return
            time.sleep(0.05)

    def stop(self) -> None:
        self._stop_requested = True
        with self._lock:
            if not self._connected or self._tts_control is None:
                return
            try:
                self._tts_control.Stop()
            except Exception as exc:
                logger.warning("Stop failed: %s", exc)

    def keepalive(self) -> None:
        with self._lock:
            if not self._connected or self._tts_control is None:
                return
            try:
                _ = self._tts_control.Status
                self._touch()
            except Exception:
                logger.info("A.I.VOICE connection lost, reconnecting...")
                self._connected = False
                self.connect()

    def seconds_since_activity(self) -> float:
        return time.monotonic() - self._last_activity

    def _touch(self) -> None:
        self._last_activity = time.monotonic()

    def _ensure_connected(self) -> None:
        if not self._connected:
            self.connect()

    def _set_voice_preset(self, preset_name: str) -> None:
        voices = list(self._tts_control.VoicePresetNames)
        if preset_name not in voices:
            raise AivoiceError(
                f"Voice preset '{preset_name}' not found. Available: {', '.join(voices)}"
            )
        self._tts_control.CurrentVoicePresetName = preset_name

    def _apply_master_control(self) -> None:
        if not self.master_control:
            return
        try:
            existing = json.loads(self._tts_control.MasterControl)
        except Exception:
            existing = {}
        merged = {**existing, **self.master_control}
        payload = json.dumps(merged, ensure_ascii=False)
        self._tts_control.MasterControl = payload

    def _ensure_text_mode(self) -> None:
        """Editor defaults to List mode; Text/Play only work in Text mode."""
        if self._text_edit_mode is None:
            return
        if self._tts_control.TextEditMode != self._text_edit_mode.Text:
            self._tts_control.TextEditMode = self._text_edit_mode.Text
            logger.info("Switched A.I.VOICE Editor to Text input mode")
