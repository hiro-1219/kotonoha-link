from __future__ import annotations

from typing import Protocol

from kotonoha_link.perception.models import PerceptionFrame


class PerceptionBackend(Protocol):
    model: str

    def analyze(self, frame: PerceptionFrame, prompt: str) -> str:
        """Return a natural-language description of the frame."""
