from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import uuid4

SemanticCategory = Literal["preference", "fact", "person", "project", "procedure"]


@dataclass
class EpisodicMemory:
    id: str
    session_id: str
    timestamp: datetime
    user_text: str
    assistant_text: str
    keywords: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    strength: float = 1.0
    last_accessed: datetime | None = None
    access_count: int = 0
    consolidated_at: datetime | None = None

    @classmethod
    def create(
        cls,
        *,
        session_id: str,
        user_text: str,
        assistant_text: str,
        keywords: list[str],
        entities: list[str],
        timestamp: datetime | None = None,
    ) -> EpisodicMemory:
        now = timestamp or datetime.now()
        return cls(
            id=str(uuid4()),
            session_id=session_id,
            timestamp=now,
            user_text=user_text,
            assistant_text=assistant_text,
            keywords=keywords,
            entities=entities,
            strength=1.0,
            last_accessed=now,
            access_count=0,
        )

    @property
    def full_text(self) -> str:
        return f"{self.user_text} {self.assistant_text}"


@dataclass
class SemanticMemory:
    id: str
    category: SemanticCategory
    content: str
    confidence: float = 0.5
    source_episode_ids: list[str] = field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    strength: float = 0.5
    keywords: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)

    @classmethod
    def create(
        cls,
        *,
        category: SemanticCategory,
        content: str,
        confidence: float,
        source_episode_ids: list[str],
        keywords: list[str],
        entities: list[str],
        timestamp: datetime | None = None,
    ) -> SemanticMemory:
        now = timestamp or datetime.now()
        return cls(
            id=str(uuid4()),
            category=category,
            content=content,
            confidence=confidence,
            source_episode_ids=source_episode_ids,
            created_at=now,
            updated_at=now,
            strength=confidence,
            keywords=keywords,
            entities=entities,
        )


@dataclass
class Association:
    from_id: str
    to_id: str
    weight: float = 0.1


@dataclass
class RetrievedMemory:
    episodic: list[EpisodicMemory]
    semantic: list[SemanticMemory]
