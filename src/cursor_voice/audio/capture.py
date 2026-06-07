from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import numpy as np
import sounddevice as sd
from pynput import keyboard

logger = logging.getLogger(__name__)


class PushToTalkCapture:
    """Record microphone audio while a hotkey is held."""

    def __init__(
        self,
        hotkey: str = "f9",
        sample_rate: int = 16000,
        on_state_change: Callable[[bool], None] | None = None,
    ) -> None:
        self.sample_rate = sample_rate
        self.on_state_change = on_state_change
        self._hotkey = self._parse_hotkey(hotkey)
        self._recording = False
        self._frames: list[np.ndarray] = []
        self._stream: sd.InputStream | None = None
        self._lock = threading.Lock()
        self._listener: keyboard.Listener | None = None

    def start_listener(self) -> None:
        self._listener = keyboard.Listener(
            on_press=self._on_press,
            on_release=self._on_release,
        )
        self._listener.start()
        logger.info("Push-to-talk active (hotkey=%s)", self._hotkey)

    def stop_listener(self) -> None:
        if self._listener:
            self._listener.stop()
            self._listener = None
        self._stop_stream()

    def wait_for_recording(self, stop_event: threading.Event) -> np.ndarray | None:
        """Block until a recording completes. Returns audio or None on stop."""
        while not stop_event.is_set():
            if self._recording:
                stop_event.wait(0.05)
                continue
            with self._lock:
                if self._frames:
                    audio = np.concatenate(self._frames)
                    self._frames.clear()
                    if audio.size > self.sample_rate // 5:
                        return audio
            stop_event.wait(0.05)
        return None

    def _on_press(self, key) -> None:
        if not self._matches(key):
            return
        with self._lock:
            if self._recording:
                return
            self._recording = True
            self._frames = []
            self._start_stream()
            if self.on_state_change:
                self.on_state_change(True)

    def _on_release(self, key) -> None:
        if not self._matches(key):
            return
        with self._lock:
            if not self._recording:
                return
            self._recording = False
            self._stop_stream()
            if self.on_state_change:
                self.on_state_change(False)

    def _start_stream(self) -> None:
        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            callback=self._audio_callback,
        )
        self._stream.start()

    def _stop_stream(self) -> None:
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def _audio_callback(self, indata, _frames, _time, _status) -> None:
        if self._recording:
            self._frames.append(indata.copy())

    def _matches(self, key) -> bool:
        try:
            if hasattr(key, "char") and key.char:
                return key.char.lower() == self._hotkey
        except AttributeError:
            pass
        key_name = str(key).replace("Key.", "").lower()
        return key_name == self._hotkey

    @staticmethod
    def _parse_hotkey(hotkey: str) -> str:
        return hotkey.lower().replace("key.", "")

    @staticmethod
    def list_input_devices() -> list[str]:
        devices = sd.query_devices()
        return [
            d["name"]
            for d in devices
            if d.get("max_input_channels", 0) > 0
        ]
