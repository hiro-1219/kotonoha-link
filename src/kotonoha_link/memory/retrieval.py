from __future__ import annotations

import math
import re
from datetime import datetime

from kotonoha_link.memory.extract import extract_entities, extract_keywords, normalize_text
from kotonoha_link.memory.models import EpisodicMemory, SemanticMemory

_TOKEN_SPLIT_RE = re.compile(r"[\s\u3000]+")


class BM25:
    """Lightweight Okapi BM25 over token lists."""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._docs: list[list[str]] = []
        self._avg_dl = 0.0
        self._df: dict[str, int] = {}
        self._n = 0

    def fit(self, documents: list[str]) -> None:
        self._docs = [_tokenize(doc) for doc in documents]
        self._n = len(self._docs)
        if self._n == 0:
            self._avg_dl = 0.0
            self._df = {}
            return
        lengths = [len(doc) for doc in self._docs]
        self._avg_dl = sum(lengths) / self._n
        df: dict[str, int] = {}
        for doc in self._docs:
            for term in set(doc):
                df[term] = df.get(term, 0) + 1
        self._df = df

    def score_query(self, query: str, doc_index: int) -> float:
        if doc_index < 0 or doc_index >= self._n:
            return 0.0
        query_terms = _tokenize(query)
        doc = self._docs[doc_index]
        if not query_terms or not doc:
            return 0.0
        dl = len(doc)
        score = 0.0
        for term in query_terms:
            if term not in self._df:
                continue
            tf = doc.count(term)
            idf = math.log(1 + (self._n - self._df[term] + 0.5) / (self._df[term] + 0.5))
            denom = tf + self.k1 * (1 - self.b + self.b * dl / max(self._avg_dl, 1))
            score += idf * (tf * (self.k1 + 1)) / denom
        return score


def _tokenize(text: str) -> list[str]:
    normalized = normalize_text(text).lower()
    tokens: list[str] = []
    for part in _TOKEN_SPLIT_RE.split(normalized):
        if len(part) >= 2:
            tokens.append(part)
    tokens.extend(extract_keywords(normalized))
    return tokens


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    intersection = len(a & b)
    union = len(a | b)
    return intersection / union if union else 0.0


def recency_boost(last_accessed: datetime | None, now: datetime) -> float:
    if last_accessed is None:
        return 0.0
    hours = max((now - last_accessed).total_seconds() / 3600.0, 0.0)
    return 1.0 / (1.0 + hours / 24.0)


def score_episode(
    cue: str,
    episode: EpisodicMemory,
    *,
    bm25: BM25,
    doc_index: int,
    now: datetime,
    w_bm25: float = 1.0,
    w_entity: float = 1.2,
    w_recency: float = 0.3,
    w_strength: float = 0.6,
    w_assoc: float = 0.0,
    association_bonus: float = 0.0,
) -> float:
    cue_entities = set(extract_entities(cue))
    return (
        w_bm25 * bm25.score_query(cue, doc_index)
        + w_entity * jaccard(cue_entities, set(episode.entities))
        + w_recency * recency_boost(episode.last_accessed or episode.timestamp, now)
        + w_strength * episode.strength
        + w_assoc * association_bonus
    )


def score_semantic(
    cue: str,
    memory: SemanticMemory,
    *,
    bm25: BM25,
    doc_index: int,
    now: datetime,
    w_bm25: float = 1.0,
    w_entity: float = 0.8,
    w_recency: float = 0.4,
    w_strength: float = 0.7,
    w_assoc: float = 0.0,
    association_bonus: float = 0.0,
) -> float:
    cue_entities = set(extract_entities(cue))
    return (
        w_bm25 * bm25.score_query(cue, doc_index)
        + w_entity * jaccard(cue_entities, set(memory.entities))
        + w_recency * recency_boost(memory.updated_at or memory.created_at, now)
        + w_strength * memory.strength
        + w_assoc * association_bonus
    )


def rank_episodes(
    cue: str,
    episodes: list[EpisodicMemory],
    *,
    now: datetime | None = None,
    neighbor_weights: dict[str, float] | None = None,
    limit: int = 3,
) -> list[tuple[EpisodicMemory, float]]:
    if not episodes:
        return []
    now = now or datetime.now()
    texts = [ep.full_text for ep in episodes]
    bm25 = BM25()
    bm25.fit(texts)
    scored: list[tuple[EpisodicMemory, float]] = []
    for index, episode in enumerate(episodes):
        bonus = (neighbor_weights or {}).get(episode.id, 0.0)
        score = score_episode(
            cue,
            episode,
            bm25=bm25,
            doc_index=index,
            now=now,
            association_bonus=bonus,
            w_assoc=0.3 if bonus else 0.0,
        )
        scored.append((episode, score))
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:limit]


def rank_semantic(
    cue: str,
    memories: list[SemanticMemory],
    *,
    now: datetime | None = None,
    neighbor_weights: dict[str, float] | None = None,
    limit: int = 5,
) -> list[tuple[SemanticMemory, float]]:
    if not memories:
        return []
    now = now or datetime.now()
    texts = [m.content for m in memories]
    bm25 = BM25()
    bm25.fit(texts)
    scored: list[tuple[SemanticMemory, float]] = []
    for index, memory in enumerate(memories):
        bonus = (neighbor_weights or {}).get(memory.id, 0.0)
        score = score_semantic(
            cue,
            memory,
            bm25=bm25,
            doc_index=index,
            now=now,
            association_bonus=bonus,
            w_assoc=0.3 if bonus else 0.0,
        )
        scored.append((memory, score))
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:limit]
