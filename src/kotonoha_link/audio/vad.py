from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import numpy as np
import sounddevice as sd
import webrtcvad

logger = logging.getLogger(__name__)

VAD_FRAME_MS = 30


class VadCapture:
    """Capture speech using WebRTC VAD until silence is detected."""

    def __init__(
        self,
        sample_rate: int = 16000,
        silence_ms: int = 800,
        on_state_change: Callable[[bool], None] | None = None,
    ) -> None:
        if sample_rate not in (8000, 16000, 32000, 48000):
            raise ValueError("webrtcvad requires sample_rate 8000, 16000, 32000, or 48000")
        self.sample_rate = sample_rate
        self.silence_ms = silence_ms
        self.on_state_change = on_state_change
        self._vad = webrtcvad.Vad(2)
        self._frame_samples = int(sample_rate * VAD_FRAME_MS / 1000)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._result: np.ndarray | None = None
        self._result_event = threading.Event()

    def start(self) -> None:
        self._stop_event.clear()
        self._result = None
        self._result_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        logger.info("VAD capture started")

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def wait_for_utterance(self, timeout: float | None = None) -> np.ndarray | None:
        if not self._thread or not self._thread.is_alive():
            self.start()
        if not self._result_event.wait(timeout=timeout):
            return None
        return self._result

    def _run(self) -> None:
        frames: list[np.ndarray] = []
        silence_frames = 0
        silence_limit = max(1, self.silence_ms // VAD_FRAME_MS)
        speaking = False

        with sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="int16",
            blocksize=self._frame_samples,
        ) as stream:
            while not self._stop_event.is_set():
                data, _ = stream.read(self._frame_samples)
                pcm = data[:, 0].tobytes()
                is_speech = self._vad.is_speech(pcm, self.sample_rate)

                if is_speech:
                    if not speaking and self.on_state_change:
                        self.on_state_change(True)
                    speaking = True
                    silence_frames = 0
                    frames.append(data.copy())
                elif speaking:
                    silence_frames += 1
                    frames.append(data.copy())
                    if silence_frames >= silence_limit:
                        if self.on_state_change:
                            self.on_state_change(False)
                        audio = np.concatenate(frames).astype(np.float32) / 32768.0
                        self._result = audio
                        self._result_event.set()
                        return

        if speaking and frames:
            audio = np.concatenate(frames).astype(np.float32) / 32768.0
            self._result = audio
            self._result_event.set()
