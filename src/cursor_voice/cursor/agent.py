from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Iterator

from cursor_sdk import Agent, Client, LocalAgentOptions

from cursor_voice.config import AppConfig
from cursor_voice.cursor.bridge_fix import apply_windows_bridge_fix
from cursor_voice.cursor.persona import build_bootstrap_prompt

if TYPE_CHECKING:
    from cursor_voice.memory.system import MemorySystem

logger = logging.getLogger(__name__)


class CursorAgentBridge:
    """Wrap Cursor SDK Agent for multi-turn conversation."""

    def __init__(
        self,
        config: AppConfig,
        *,
        memory: MemorySystem | None = None,
        session_id: str | None = None,
    ) -> None:
        self.config = config
        self.api_key = config.cursor_api_key
        self.cwd = str(config.workspace_path)
        self.model = config.cursor.model
        self.memory = memory
        self.session_id = session_id
        self._client: Client | None = None
        self._agent: Agent | None = None

    def start(self) -> None:
        apply_windows_bridge_fix()
        sources = tuple(self.config.cursor.setting_sources)
        local = LocalAgentOptions(
            cwd=self.cwd,
            setting_sources=sources if sources else None,
        )
        self._client = Client.launch_bridge(
            workspace=self.cwd,
            local=local,
        )
        self._agent = Agent.create(
            model=self.model,
            api_key=self.api_key,
            local=local,
            client=self._client,
        )
        logger.info(
            "Cursor Agent started (model=%s, cwd=%s, setting_sources=%s)",
            self.model,
            self.cwd,
            list(sources),
        )
        self._bootstrap_persona()

    def _bootstrap_persona(self) -> None:
        prompt = build_bootstrap_prompt(self.config)
        if not prompt or self._agent is None:
            return
        logger.info("Injecting voice persona bootstrap prompt")
        run = self._agent.send(prompt)
        result = run.wait()
        if result.status == "error":
            logger.warning("Persona bootstrap failed: %s", result.id)
        else:
            logger.info("Persona bootstrap complete")

    def send(self, text: str):
        if self._agent is None:
            raise RuntimeError("Agent not started. Call start() first.")
        payload = text
        if self.memory is not None and self.memory.settings.enabled:
            payload = self.memory.wrap_user_message(
                text,
                session_id=self.session_id,
            )
        logger.info("Sending to Cursor Agent: %s", payload[:120])
        return self._agent.send(payload)

    def stream_text(self, run) -> Iterator[str]:
        if hasattr(run, "iter_text"):
            yield from run.iter_text()
            return
        for message in run.stream():
            if getattr(message, "type", None) != "assistant":
                continue
            content = getattr(getattr(message, "message", None), "content", None)
            if not content:
                continue
            for block in content:
                if getattr(block, "type", None) == "text":
                    text = getattr(block, "text", "")
                    if text:
                        yield text

    def wait(self, run):
        return run.wait()

    def close(self) -> None:
        if self._agent is not None:
            try:
                self._agent.close()
            except Exception as exc:
                logger.warning("Agent close failed: %s", exc)
            self._agent = None
        if self._client is not None:
            try:
                self._client.close()
            except Exception as exc:
                logger.warning("Client close failed: %s", exc)
            self._client = None
        logger.info("Cursor Agent closed")
