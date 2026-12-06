from __future__ import annotations

from typing import Protocol

from cursor_voice.perception.models import PerceptionFrame


class PerceptionSource(Protocol):
    source_id: str

    def capture(self) -> PerceptionFrame:
        """Capture a single frame from this source."""
