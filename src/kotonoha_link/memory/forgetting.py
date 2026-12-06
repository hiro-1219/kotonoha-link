from __future__ import annotations

from datetime import datetime

from kotonoha_link.memory.models import EpisodicMemory, SemanticMemory


def apply_decay(
    strength: float,
    *,
    reference: datetime,
    now: datetime,
    half_life_days: float,
    decay_exponent: float,
) -> float:
    if half_life_days <= 0:
        return strength
    elapsed_days = max((now - reference).total_seconds() / 86400.0, 0.0)
    factor = (1.0 + elapsed_days / half_life_days) ** (-decay_exponent)
    return max(0.0, min(1.0, strength * factor))


def decay_episode(
    episode: EpisodicMemory,
    *,
    now: datetime,
    half_life_days: float,
    decay_exponent: float,
) -> EpisodicMemory:
    reference = episode.last_accessed or episode.timestamp
    episode.strength = apply_decay(
        episode.strength,
        reference=reference,
        now=now,
        half_life_days=half_life_days,
        decay_exponent=decay_exponent,
    )
    return episode


def decay_semantic(
    memory: SemanticMemory,
    *,
    now: datetime,
    half_life_days: float,
    decay_exponent: float,
) -> SemanticMemory:
    reference = memory.updated_at or memory.created_at or now
    memory.strength = apply_decay(
        memory.strength,
        reference=reference,
        now=now,
        half_life_days=half_life_days,
        decay_exponent=decay_exponent,
    )
    return memory


def should_forget_episode(
    episode: EpisodicMemory,
    *,
    forget_threshold: float,
) -> bool:
    return (
        episode.strength < forget_threshold
        and episode.consolidated_at is not None
    )
