from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from kotonoha_link.memory.consolidation import Consolidator
from kotonoha_link.memory.extract import extract_entities, extract_keywords
from kotonoha_link.memory.forgetting import decay_episode, decay_semantic
from kotonoha_link.memory.models import EpisodicMemory, RetrievedMemory, SemanticMemory
from kotonoha_link.memory.retrieval import rank_episodes, rank_semantic
from kotonoha_link.memory.store import MemoryStore, default_memory_dir, resolve_store_path


@dataclass
class MemorySettings:
    enabled: bool = True
    store_dir: Path | None = None
    max_episodes: int = 3
    max_semantics: int = 5
    max_context_chars: int = 600
    consolidate_every_n_turns: int = 10
    half_life_days: float = 7.0
    decay_exponent: float = 1.1
    forget_threshold: float = 0.05
    retrieval_boost: float = 0.1


class MemorySystem:
    def __init__(self, settings: MemorySettings) -> None:
        self.settings = settings
        db_path = resolve_store_path(settings.store_dir)
        self.store = MemoryStore(db_path)
        self._consolidator = Consolidator(
            self.store,
            half_life_days=settings.half_life_days,
            decay_exponent=settings.decay_exponent,
            forget_threshold=settings.forget_threshold,
        )
        self._turn_count = 0

    @property
    def db_path(self) -> Path:
        return self.store.db_path

    def close(self) -> None:
        self.store.close()

    def record_turn(
        self,
        *,
        session_id: str,
        user_text: str,
        assistant_text: str,
        timestamp: datetime | None = None,
    ) -> EpisodicMemory:
        combined = f"{user_text} {assistant_text}"
        episode = EpisodicMemory.create(
            session_id=session_id,
            user_text=user_text,
            assistant_text=assistant_text,
            keywords=extract_keywords(combined),
            entities=extract_entities(combined),
            timestamp=timestamp,
        )
        self.store.insert_episode(episode)
        self._turn_count += 1
        if (
            self.settings.consolidate_every_n_turns > 0
            and self._turn_count % self.settings.consolidate_every_n_turns == 0
        ):
            self.consolidate()
        return episode

    def retrieve(
        self,
        cue: str,
        *,
        session_id: str | None = None,
        now: datetime | None = None,
    ) -> RetrievedMemory:
        now = now or datetime.now()
        episodes = self.store.list_episodes(exclude_session_id=session_id)
        semantics = self.store.list_semantic()

        for episode in episodes:
            decay_episode(
                episode,
                now=now,
                half_life_days=self.settings.half_life_days,
                decay_exponent=self.settings.decay_exponent,
            )
            self.store.update_episode(episode)
        for memory in semantics:
            decay_semantic(
                memory,
                now=now,
                half_life_days=self.settings.half_life_days,
                decay_exponent=self.settings.decay_exponent,
            )
            self.store.update_semantic(memory, memory.content.lower())

        neighbor_weights = self._neighbor_weights_for_cue(cue, episodes, semantics)
        ranked_episodes = rank_episodes(
            cue,
            episodes,
            now=now,
            neighbor_weights=neighbor_weights,
            limit=self.settings.max_episodes,
        )
        ranked_semantic = rank_semantic(
            cue,
            semantics,
            now=now,
            neighbor_weights=neighbor_weights,
            limit=self.settings.max_semantics,
        )

        selected_episodes = [item[0] for item in ranked_episodes if item[1] > 0]
        selected_semantic = [item[0] for item in ranked_semantic if item[1] > 0]

        for episode in selected_episodes:
            self._boost_episode(episode, now=now)
        for memory in selected_semantic:
            self._boost_semantic(memory, now=now)

        return RetrievedMemory(episodic=selected_episodes, semantic=selected_semantic)

    def build_context(
        self,
        cue: str,
        *,
        session_id: str | None = None,
        now: datetime | None = None,
    ) -> str:
        retrieved = self.retrieve(cue, session_id=session_id, now=now)
        if not retrieved.episodic and not retrieved.semantic:
            return ""

        lines = ["[記憶 — 参考情報。ユーザーには直接言及しない]"]
        if retrieved.semantic:
            lines.append("意味:")
            for memory in retrieved.semantic:
                lines.append(f"- {memory.content}")
        if retrieved.episodic:
            lines.append("過去の会話:")
            for episode in retrieved.episodic:
                snippet = (
                    f"ユーザー「{episode.user_text}」→ "
                    f"応答「{episode.assistant_text}」"
                )
                lines.append(f"- {snippet}")

        context = "\n".join(lines)
        if len(context) > self.settings.max_context_chars:
            context = context[: self.settings.max_context_chars].rstrip() + "…"
        return context

    def wrap_user_message(
        self,
        user_text: str,
        *,
        session_id: str | None = None,
        now: datetime | None = None,
    ) -> str:
        context = self.build_context(user_text, session_id=session_id, now=now)
        if not context:
            return user_text
        return f"{context}\n\n---\n\n{user_text}"

    def consolidate(self) -> int:
        return self._consolidator.run()

    def list_episodes(self) -> list[EpisodicMemory]:
        return self.store.list_episodes()

    def list_semantic(self) -> list[SemanticMemory]:
        return self.store.list_semantic()

    def forget_all(self) -> None:
        self.store.clear_all()

    def _boost_episode(self, episode: EpisodicMemory, *, now: datetime) -> None:
        episode.strength = min(1.0, episode.strength + self.settings.retrieval_boost)
        episode.access_count += 1
        episode.last_accessed = now
        self.store.update_episode(episode)

    def _boost_semantic(self, memory: SemanticMemory, *, now: datetime) -> None:
        memory.strength = min(1.0, memory.strength + self.settings.retrieval_boost)
        memory.updated_at = now
        self.store.update_semantic(memory, memory.content.lower())

    def _neighbor_weights_for_cue(
        self,
        cue: str,
        episodes: list[EpisodicMemory],
        semantics: list[SemanticMemory],
    ) -> dict[str, float]:
        cue_keys = set(extract_keywords(cue)) | set(extract_entities(cue))
        if not cue_keys:
            return {}

        weights: dict[str, float] = {}
        for episode in episodes:
            overlap = cue_keys & (set(episode.keywords) | set(episode.entities))
            if overlap:
                for neighbor_id, weight in self.store.get_neighbors(episode.id):
                    weights[neighbor_id] = max(weights.get(neighbor_id, 0.0), weight)
        for memory in semantics:
            overlap = cue_keys & (set(memory.keywords) | set(memory.entities))
            if overlap:
                for neighbor_id, weight in self.store.get_neighbors(memory.id):
                    weights[neighbor_id] = max(weights.get(neighbor_id, 0.0), weight)
        return weights


def memory_settings_from_config(config) -> MemorySettings:
    memory = getattr(config, "memory", None)
    if memory is None:
        return MemorySettings(enabled=False)
    store_dir = memory.store_dir
    if store_dir is not None:
        store_dir = Path(store_dir)
    return MemorySettings(
        enabled=memory.enabled,
        store_dir=store_dir,
        max_episodes=memory.max_episodes,
        max_semantics=memory.max_semantics,
        max_context_chars=memory.max_context_chars,
        consolidate_every_n_turns=memory.consolidate_every_n_turns,
        half_life_days=memory.half_life_days,
        decay_exponent=memory.decay_exponent,
        forget_threshold=memory.forget_threshold,
        retrieval_boost=memory.retrieval_boost,
    )


def default_store_dir() -> Path:
    return default_memory_dir()
