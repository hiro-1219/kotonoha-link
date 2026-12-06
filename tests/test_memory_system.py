from datetime import datetime, timedelta

from kotonoha_link.memory.system import MemorySettings, MemorySystem


def test_memory_system_e2e(tmp_path):
    settings = MemorySettings(
        enabled=True,
        store_dir=tmp_path,
        max_episodes=2,
        max_semantics=3,
        consolidate_every_n_turns=0,
    )
    session_old = "session-old"

    system = MemorySystem(settings)
    system.record_turn(
        session_id=session_old,
        user_text="コーヒーが好きです",
        assistant_text="覚えました",
        timestamp=datetime.now() - timedelta(days=1),
    )
    system.consolidate()
    system.close()

    system2 = MemorySystem(settings)
    context = system2.build_context(
        "コーヒーの話",
        session_id="session-new",
        now=datetime.now(),
    )
    assert "コーヒー" in context
    assert "覚えました" not in context or "過去の会話" in context

    system2.record_turn(
        session_id="session-new",
        user_text="今日もコーヒーを飲む",
        assistant_text="いいですね",
    )
    system2.consolidate()
    semantics = system2.list_semantic()
    assert any("コーヒー" in s.content for s in semantics)
    system2.close()


def test_wrap_user_message_includes_context(tmp_path):
    settings = MemorySettings(enabled=True, store_dir=tmp_path)
    system = MemorySystem(settings)
    system.record_turn(
        session_id="s1",
        user_text="Pythonが好き",
        assistant_text="了解",
    )
    system.consolidate()
    wrapped = system.wrap_user_message(
        "Pythonについて",
        session_id="s2",
    )
    assert "[記憶" in wrapped
    assert "Pythonについて" in wrapped
    system.close()


def test_forget_all(tmp_path):
    settings = MemorySettings(enabled=True, store_dir=tmp_path)
    system = MemorySystem(settings)
    system.record_turn(
        session_id="s1",
        user_text="テスト",
        assistant_text="OK",
    )
    assert len(system.list_episodes()) == 1
    system.forget_all()
    assert len(system.list_episodes()) == 0
    system.close()
