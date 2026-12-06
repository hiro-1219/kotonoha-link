from unittest.mock import MagicMock

import pytest

from kotonoha_link.config import AppConfig
from kotonoha_link.cursor.dual_agent import DualAgentPipeline
from kotonoha_link.cursor.prompts import InterpretResult


@pytest.fixture
def pipeline(tmp_path):
    config = AppConfig()
    config.cursor.dual_agent.enabled = True
    config.cursor.workspace = str(tmp_path)
    memory = MagicMock()
    memory.settings.enabled = True
    memory.build_context.return_value = ""
    p = DualAgentPipeline(config, memory=memory, session_id="sess-1")
    return p, memory


def test_casual_turn_skips_thinking(pipeline):
    p, memory = pipeline
    p._interpret = MagicMock(
        return_value=InterpretResult(
            needs_thinking=False,
            thinking_brief=None,
            direct_reply="やあ、元気？",
        )
    )
    p._run_thinking = MagicMock()
    p._stream_speak = MagicMock(return_value="やあ、元気？")
    deltas: list[str] = []

    result = p.process_turn(
        "こんにちは",
        on_filler=lambda t: None,
        on_text_delta=deltas.append,
    )

    assert result.needs_thinking is False
    assert result.thinking_text is None
    assert result.spoken_text == "やあ、元気？"
    p._run_thinking.assert_not_called()
    memory.record_turn.assert_called_once_with(
        session_id="sess-1",
        user_text="こんにちは",
        assistant_text="やあ、元気？",
    )


def test_task_turn_runs_thinking(pipeline):
    p, memory = pipeline
    p._interpret = MagicMock(
        return_value=InterpretResult(
            needs_thinking=True,
            thinking_brief="README を読んで要約",
            direct_reply=None,
        )
    )
    p._run_thinking = MagicMock(return_value="要約: 音声会話ツール")
    p._stream_speak = MagicMock(return_value="README 読んだで")
    filler_calls: list[str] = []

    result = p.process_turn(
        "README 教えて",
        on_filler=filler_calls.append,
        on_text_delta=lambda d: None,
    )

    assert result.needs_thinking is True
    assert result.thinking_text == "要約: 音声会話ツール"
    p._run_thinking.assert_called_once_with("README を読んで要約")
    assert len(filler_calls) == 1
    memory.record_turn.assert_called_once()


def test_memory_not_on_thinking_side(pipeline):
    """Memory record goes through pipeline (World Model path), not thinking."""
    p, _memory = pipeline
    assert p.thinking.memory is None if hasattr(p.thinking, "memory") else True
    assert p.world_model.memory is p.memory
