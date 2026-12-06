from __future__ import annotations

import threading
from datetime import datetime

from kotonoha_link.perception.models import PerceptionFrame


class BufferFrameSource:
    """In-memory frame buffer for HTTP clients and tests."""

    def __init__(self, source_id: str = "buffer:default") -> None:
        self.source_id = source_id
        self._lock = threading.Lock()
        self._latest: PerceptionFrame | None = None

    def push(
        self,
        image_jpeg: bytes,
        *,
        width: int,
        height: int,
        source_id: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> PerceptionFrame:
        frame = PerceptionFrame.create(
            source_id=source_id or self.source_id,
            image_jpeg=image_jpeg,
            width=width,
            height=height,
            metadata=metadata,
            captured_at=datetime.now(),
        )
        with self._lock:
            self._latest = frame
        return frame

    def capture(self) -> PerceptionFrame:
        with self._lock:
            if self._latest is None:
                raise RuntimeError("No frame in buffer")
            return self._latest

    def peek(self) -> PerceptionFrame | None:
        with self._lock:
            return self._latest
