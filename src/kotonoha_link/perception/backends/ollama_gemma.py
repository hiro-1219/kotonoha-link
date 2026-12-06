from __future__ import annotations

import base64
import logging

import httpx

from kotonoha_link.perception.models import PerceptionFrame

logger = logging.getLogger(__name__)


class OllamaGemmaBackend:
    """Analyze frames via Ollama Gemma 4 multimodal API."""

    def __init__(
        self,
        *,
        host: str = "http://127.0.0.1:11434",
        model: str = "gemma4:e4b",
        timeout_sec: float = 60.0,
    ) -> None:
        self.host = host.rstrip("/")
        self.model = model
        self.timeout_sec = timeout_sec

    def analyze(self, frame: PerceptionFrame, prompt: str) -> str:
        image_b64 = base64.b64encode(frame.image_jpeg).decode("ascii")
        payload = {
            "model": self.model,
            "stream": False,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [image_b64],
                }
            ],
        }
        with httpx.Client(timeout=self.timeout_sec) as client:
            response = client.post(f"{self.host}/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()
        message = data.get("message") or {}
        content = message.get("content", "")
        if not content:
            raise RuntimeError("Ollama returned empty description")
        logger.info("Ollama perception complete (%d chars)", len(content))
        return content.strip()

    def check_connection(self) -> bool:
        try:
            with httpx.Client(timeout=5.0) as client:
                response = client.get(f"{self.host}/api/tags")
                return response.status_code == 200
        except Exception:
            return False

    def has_model(self) -> bool:
        try:
            with httpx.Client(timeout=5.0) as client:
                response = client.get(f"{self.host}/api/tags")
                response.raise_for_status()
                models = response.json().get("models", [])
                names = {m.get("name", "") for m in models}
                prefix = self.model.split(":")[0]
                return any(
                    n == self.model or n.startswith(f"{self.model}:")
                    or n.startswith(f"{prefix}:")
                    for n in names
                )
        except Exception:
            return False
