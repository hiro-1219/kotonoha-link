from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from kotonoha_link.config import AppConfig
from kotonoha_link.cursor.agent import ThinkingAgentBridge, WorldModelAgentBridge
from kotonoha_link.cursor.prompts import (
    InterpretResult,
    build_interpret_prompt,
    build_speak_prompt,
    parse_interpret_response,
    pick_filler_phrase,
    truncate_thinking,
)
from kotonoha_link.memory.system import MemorySystem

logger = logging.getLogger(__name__)


@dataclass
class TurnResult:
    spoken_text: str
    thinking_text: str | None
    needs_thinking: bool


class DualAgentPipeline:
    """World Model interpret → Thinking (optional) → World Model speak."""

    def __init__(
        self,
        config: AppConfig,
        *,
        memory: MemorySystem | None,
        session_id: str,
    ) -> None:
        self.config = config
        self.memory = memory
        self.session_id = session_id
        self.thinking = ThinkingAgentBridge(config)
        self.world_model = WorldModelAgentBridge(
            config,
            memory=memory,
            session_id=session_id,
        )

    def start(self) -> None:
        self.world_model.start()
        self.thinking.start()

    def close(self) -> None:
        self.thinking.close()
        self.world_model.close()

    def process_turn(
        self,
        user_text: str,
        *,
        perception_context: str = "",
        on_filler: Callable[[str], None] | None = None,
        on_text_delta: Callable[[str], None],
    ) -> TurnResult:
        memory_ctx = self.world_model.memory_context(user_text)
        interpret = self._interpret(user_text, memory_ctx, perception_context)

        thinking_text: str | None = None
        if interpret.needs_thinking:
            if (
                self.config.cursor.dual_agent.filler_enabled
                and on_filler is not None
            ):
                on_filler(pick_filler_phrase(self.config.tts.aivoice.voice_preset))
            assert interpret.thinking_brief is not None
            thinking_text = self._run_thinking(interpret.thinking_brief)

        spoken = self._stream_speak(
            user_text,
            memory_ctx=memory_ctx,
            perception_context=perception_context,
            findings=thinking_text,
            direct_reply=interpret.direct_reply if not interpret.needs_thinking else None,
            on_text_delta=on_text_delta,
        )

        if self.memory is not None and spoken:
            self.memory.record_turn(
                session_id=self.session_id,
                user_text=user_text,
                assistant_text=spoken,
            )

        return TurnResult(
            spoken_text=spoken,
            thinking_text=thinking_text,
            needs_thinking=interpret.needs_thinking,
        )

    def _interpret(
        self,
        user_text: str,
        memory_ctx: str,
        perception_context: str,
    ) -> InterpretResult:
        prompt = build_interpret_prompt(
            user_text, memory_ctx, perception_context=perception_context
        )
        run = self.world_model.send(prompt)
        raw = self.world_model.collect_text(run)
        return parse_interpret_response(raw)

    def _run_thinking(self, brief: str) -> str:
        run = self.thinking.send(brief)
        text = self.thinking.collect_text(run)
        return truncate_thinking(
            text,
            self.config.cursor.dual_agent.thinking_max_chars,
        )

    def _stream_speak(
        self,
        user_text: str,
        *,
        memory_ctx: str,
        perception_context: str,
        findings: str | None,
        direct_reply: str | None,
        on_text_delta: Callable[[str], None],
    ) -> str:
        prompt = build_speak_prompt(
            user_text,
            findings=findings,
            direct_reply=direct_reply,
            memory_context=memory_ctx,
            perception_context=perception_context,
            voice_preset=self.config.tts.aivoice.voice_preset,
            max_spoken_chars=self.config.cursor.persona.max_spoken_chars,
        )
        run = self.world_model.send(prompt)
        parts: list[str] = []
        for delta in self.world_model.stream_text(run):
            parts.append(delta)
            on_text_delta(delta)
        result = self.world_model.wait(run)
        if result.status == "error":
            raise RuntimeError(f"World Model speak failed: {result.id}")
        return "".join(parts).strip()

    def stream_speak_only(
        self,
        user_text: str,
        *,
        on_text_delta: Callable[[str], None],
    ) -> str:
        """For tests — speak without full turn."""
        memory_ctx = self.world_model.memory_context(user_text)
        return self._stream_speak(
            user_text,
            memory_ctx=memory_ctx,
            perception_context="",
            findings=None,
            direct_reply="こんにちは",
            on_text_delta=on_text_delta,
        )
