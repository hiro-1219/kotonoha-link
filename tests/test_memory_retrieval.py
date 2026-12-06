from datetime import datetime, timedelta

from kotonoha_link.memory.models import EpisodicMemory, SemanticMemory
from kotonoha_link.memory.retrieval import BM25, rank_episodes, rank_semantic


def test_bm25_prefers_matching_document():
    bm25 = BM25()
    bm25.fit(["python programming", "coffee beans"])
    python_score = bm25.score_query("python code", 0)
    coffee_score = bm25.score_query("python code", 1)
    assert python_score > coffee_score


def test_rank_episodes_entity_match():
    now = datetime.now()
    episodes = [
        EpisodicMemory(
            id="1",
            session_id="s1",
            timestamp=now - timedelta(days=1),
            user_text="琴葉茜について教えて",
            assistant_text="茜ですね",
            entities=["琴葉茜"],
            keywords=["琴葉茜"],
            strength=0.5,
            last_accessed=now - timedelta(days=1),
        ),
        EpisodicMemory(
            id="2",
            session_id="s1",
            timestamp=now,
            user_text="天気はどう",
            assistant_text="晴れです",
            entities=[],
            keywords=["天気"],
            strength=0.5,
            last_accessed=now,
        ),
    ]
    ranked = rank_episodes("琴葉茜の声", episodes, now=now, limit=1)
    assert ranked[0][0].id == "1"


def test_rank_semantic_strength_bias():
    now = datetime.now()
    memories = [
        SemanticMemory(
            id="a",
            category="preference",
            content="ユーザーはコーヒーが好き",
            confidence=0.8,
            strength=0.9,
            keywords=["コーヒー"],
            entities=["コーヒー"],
            created_at=now,
            updated_at=now,
        ),
        SemanticMemory(
            id="b",
            category="fact",
            content="ユーザーは紅茶を飲む",
            confidence=0.4,
            strength=0.2,
            keywords=["紅茶"],
            entities=["紅茶"],
            created_at=now,
            updated_at=now,
        ),
    ]
    ranked = rank_semantic("コーヒー", memories, now=now, limit=1)
    assert ranked[0][0].id == "a"
