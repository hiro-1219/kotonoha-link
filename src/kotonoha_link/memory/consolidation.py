from __future__ import annotations

from datetime import datetime

from kotonoha_link.memory.extract import (
    extract_entities,
    extract_gists,
    extract_keywords,
    gist_dedup_key,
)
from kotonoha_link.memory.forgetting import decay_episode, should_forget_episode
from kotonoha_link.memory.models import Association, EpisodicMemory, SemanticMemory
from kotonoha_link.memory.store import MemoryStore


class Consolidator:
    def __init__(
        self,
        store: MemoryStore,
        *,
        half_life_days: float = 7.0,
        decay_exponent: float = 1.1,
        forget_threshold: float = 0.05,
        association_weight: float = 0.1,
    ) -> None:
        self.store = store
        self.half_life_days = half_life_days
        self.decay_exponent = decay_exponent
        self.forget_threshold = forget_threshold
        self.association_weight = association_weight

    def run(self, *, now: datetime | None = None) -> int:
        now = now or datetime.now()
        episodes = self.store.list_episodes(unconsolidated_only=True)
        created = 0
        for episode in episodes:
            created += self._consolidate_episode(episode, now=now)
            episode.consolidated_at = now
            self.store.update_episode(episode)
            self._link_associations(episode)

        self._prune_episodes(now=now)
        return created

    def _consolidate_episode(self, episode: EpisodicMemory, *, now: datetime) -> int:
        gists = extract_gists(episode.user_text, episode.assistant_text)
        created = 0
        for gist in gists:
            content_norm = gist_dedup_key(gist.category, gist.content)
            existing = self.store.find_semantic_by_norm(gist.category, content_norm)
            if existing:
                existing.confidence = min(1.0, existing.confidence + gist.confidence * 0.2)
                existing.strength = min(1.0, existing.strength + 0.05)
                existing.updated_at = now
                if episode.id not in existing.source_episode_ids:
                    existing.source_episode_ids.append(episode.id)
                self.store.update_semantic(existing, content_norm)
            else:
                memory = SemanticMemory.create(
                    category=gist.category,
                    content=gist.content,
                    confidence=gist.confidence,
                    source_episode_ids=[episode.id],
                    keywords=extract_keywords(gist.content),
                    entities=extract_entities(gist.content),
                    timestamp=now,
                )
                self.store.insert_semantic(memory, content_norm)
                created += 1
        return created

    def _link_associations(self, episode: EpisodicMemory) -> None:
        all_episodes = self.store.list_episodes()
        all_semantic = self.store.list_semantic()
        episode_keys = set(episode.keywords) | set(episode.entities)
        for other in all_episodes:
            if other.id == episode.id:
                continue
            overlap = episode_keys & (set(other.keywords) | set(other.entities))
            if overlap:
                self.store.upsert_association(
                    Association(
                        from_id=episode.id,
                        to_id=other.id,
                        weight=self.association_weight,
                    )
                )
        for semantic in all_semantic:
            overlap = episode_keys & (set(semantic.keywords) | set(semantic.entities))
            if overlap:
                self.store.upsert_association(
                    Association(
                        from_id=episode.id,
                        to_id=semantic.id,
                        weight=self.association_weight,
                    )
                )

    def _prune_episodes(self, *, now: datetime) -> None:
        for episode in self.store.list_episodes():
            decay_episode(
                episode,
                now=now,
                half_life_days=self.half_life_days,
                decay_exponent=self.decay_exponent,
            )
            self.store.update_episode(episode)
            if should_forget_episode(
                episode, forget_threshold=self.forget_threshold
            ):
                self.store.delete_episode(episode.id)
