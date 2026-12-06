from datetime import datetime

from kotonoha_link.memory.consolidation import Consolidator
from kotonoha_link.memory.models import EpisodicMemory
from kotonoha_link.memory.store import MemoryStore


def test_consolidation_merges_duplicate_gists(tmp_path):
    db = tmp_path / "memory.db"
    store = MemoryStore(db)
    now = datetime.now()
    episode1 = EpisodicMemory.create(
        session_id="s1",
        user_text="コーヒーが好きです",
        assistant_text="了解",
        keywords=["コーヒー"],
        entities=["コーヒー"],
        timestamp=now,
    )
    episode2 = EpisodicMemory.create(
        session_id="s1",
        user_text="やっぱりコーヒーが好き",
        assistant_text="覚えておくね",
        keywords=["コーヒー"],
        entities=["コーヒー"],
        timestamp=now,
    )
    store.insert_episode(episode1)
    store.insert_episode(episode2)

    consolidator = Consolidator(store)
    created = consolidator.run(now=now)
    assert created >= 1

    semantics = store.list_semantic()
    assert len(semantics) == 1
    assert semantics[0].confidence > 0.6

    episodes = store.list_episodes(unconsolidated_only=True)
    assert len(episodes) == 0

    store.close()
