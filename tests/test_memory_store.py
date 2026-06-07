from datetime import datetime

from cursor_voice.memory.models import EpisodicMemory
from cursor_voice.memory.store import MemoryStore, resolve_store_path


def test_store_persistence_roundtrip(tmp_path):
    db_path = resolve_store_path(tmp_path)
    store = MemoryStore(db_path)
    episode = EpisodicMemory.create(
        session_id="session-a",
        user_text="こんにちは",
        assistant_text="やあ",
        keywords=["こんにちは"],
        entities=[],
        timestamp=datetime.now(),
    )
    store.insert_episode(episode)
    store.close()

    reloaded = MemoryStore(db_path)
    episodes = reloaded.list_episodes()
    assert len(episodes) == 1
    assert episodes[0].user_text == "こんにちは"
    reloaded.close()


def test_exclude_current_session(tmp_path):
    db_path = resolve_store_path(tmp_path)
    store = MemoryStore(db_path)
    old = EpisodicMemory.create(
        session_id="old",
        user_text="以前の話",
        assistant_text="覚えてる",
        keywords=["以前"],
        entities=[],
    )
    current = EpisodicMemory.create(
        session_id="current",
        user_text="今の話",
        assistant_text="はい",
        keywords=["今"],
        entities=[],
    )
    store.insert_episode(old)
    store.insert_episode(current)
    filtered = store.list_episodes(exclude_session_id="current")
    assert len(filtered) == 1
    assert filtered[0].session_id == "old"
    store.close()
