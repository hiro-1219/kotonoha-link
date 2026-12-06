from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4


@dataclass
class PerceptionFrame:
    frame_id: str
    source_id: str
    captured_at: datetime
    image_jpeg: bytes
    width: int
    height: int
    metadata: dict[str, str] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        source_id: str,
        image_jpeg: bytes,
        width: int,
        height: int,
        metadata: dict[str, str] | None = None,
        captured_at: datetime | None = None,
    ) -> PerceptionFrame:
        return cls(
            frame_id=str(uuid4()),
            source_id=source_id,
            captured_at=captured_at or datetime.now(),
            image_jpeg=image_jpeg,
            width=width,
            height=height,
            metadata=metadata or {},
        )


@dataclass
class PerceptionSnapshot:
    frame_id: str
    description: str
    captured_at: datetime
    source_id: str
    model: str
    prompt_used: str

    def to_context(self, *, max_chars: int = 400) -> str:
        text = self.description.strip()
        if len(text) > max_chars:
            text = text[:max_chars].rstrip() + "…"
        return (
            f"（{self.captured_at.strftime('%H:%M:%S')} / {self.source_id}）\n{text}"
        )
