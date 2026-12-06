from datetime import datetime, timedelta

from kotonoha_link.memory.forgetting import apply_decay, should_forget_episode
from kotonoha_link.memory.models import EpisodicMemory


def test_apply_decay_decreases_over_time():
    now = datetime.now()
    past = now - timedelta(days=14)
    decayed = apply_decay(
        1.0,
        reference=past,
        now=now,
        half_life_days=7.0,
        decay_exponent=1.1,
    )
    assert 0.0 < decayed < 1.0


def test_should_forget_only_consolidated_weak():
    episode = EpisodicMemory(
        id="1",
        session_id="s",
        timestamp=datetime.now(),
        user_text="a",
        assistant_text="b",
        strength=0.01,
        consolidated_at=datetime.now(),
    )
    assert should_forget_episode(episode, forget_threshold=0.05)

    fresh = EpisodicMemory(
        id="2",
        session_id="s",
        timestamp=datetime.now(),
        user_text="a",
        assistant_text="b",
        strength=0.01,
        consolidated_at=None,
    )
    assert not should_forget_episode(fresh, forget_threshold=0.05)
