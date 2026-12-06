from __future__ import annotations

import logging

import numpy as np
from faster_whisper import WhisperModel

logger = logging.getLogger(__name__)


class WhisperSTT:
    def __init__(
        self,
        model_size: str = "small",
        device: str = "auto",
        language: str = "ja",
    ) -> None:
        resolved_device = device
        compute_type = "int8"
        if device == "auto":
            try:
                import torch

                resolved_device = "cuda" if torch.cuda.is_available() else "cpu"
            except ImportError:
                resolved_device = "cpu"
            compute_type = "float16" if resolved_device == "cuda" else "int8"

        logger.info(
            "Loading faster-whisper model=%s device=%s",
            model_size,
            resolved_device,
        )
        self.model = WhisperModel(model_size, device=resolved_device, compute_type=compute_type)
        self.language = language

    def transcribe(self, audio: np.ndarray, sample_rate: int) -> str | None:
        if audio.size == 0:
            return None

        audio_f32 = audio.astype(np.float32)
        if audio_f32.ndim > 1:
            audio_f32 = audio_f32.mean(axis=1)

        peak = np.max(np.abs(audio_f32))
        if peak > 0:
            audio_f32 = audio_f32 / peak

        segments, _ = self.model.transcribe(
            audio_f32,
            language=self.language,
            vad_filter=True,
        )
        text = "".join(segment.text for segment in segments).strip()
        if not text:
            return None
        logger.info("STT result: %s", text)
        return text

    @staticmethod
    def check_load(model_size: str = "tiny", device: str = "cpu") -> bool:
        try:
            WhisperModel(model_size, device=device, compute_type="int8")
            return True
        except Exception as exc:
            logger.error("Whisper load failed: %s", exc)
            return False
