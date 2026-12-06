from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING

from cursor_sdk import Agent, Client, LocalAgentOptions

from kotonoha_link.config import AppConfig
from kotonoha_link.cursor.bridge_fix import apply_windows_bridge_fix
from kotonoha_link.cursor.persona import build_bootstrap_prompt, is_bootstrap_ack

if TYPE_CHECKING:
    from kotonoha_link.memory.system import MemorySystem

logger = logging.getLogger(__name__)


class BaseAgentBridge:
    """Shared Cursor SDK Agent lifecycle."""

    def __init__(
        self,
        *,
        config: AppConfig,
        model: str,
        setting_sources: list[str],
        label: str,
    ) -> None:
        self.config = config
        self.api_key = config.cursor_api_key
        self.cwd = str(config.workspace_path)
        self.model = model
        self.setting_sources = setting_sources
        self.label = label
        self._client: Client | None = None
        self._agent: Agent | None = None

    def start(self, bootstrap: Callable[[], str | None] | None = None) -> None:
        apply_windows_bridge_fix()
        sources = tuple(self.setting_sources)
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
            "%s started (model=%s, setting_sources=%s)",
            self.label,
            self.model,
            list(sources),
        )
        if bootstrap is not None:
            self._run_bootstrap(bootstrap)

    def _run_bootstrap(self, bootstrap: Callable[[], str | None]) -> None:
        prompt = bootstrap()
        if not prompt or self._agent is None:
            return
        logger.info("%s bootstrap", self.label)
        run = self._agent.send(prompt)
        result = run.wait()
        if result.status == "error":
            logger.warning("%s bootstrap failed: %s", self.label, result.id)
        else:
            logger.info("%s bootstrap complete", self.label)

    def send(self, text: str):
        if self._agent is None:
            raise RuntimeError(f"{self.label} not started. Call start() first.")
        logger.info("%s send: %s", self.label, text[:120])
        return self._agent.send(text)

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

    def collect_text(self, run) -> str:
        parts = list(self.stream_text(run))
        result = run.wait()
        if result.status == "error":
            raise RuntimeError(f"{self.label} run failed: {result.id}")
        return "".join(parts).strip()

    def wait(self, run):
        return run.wait()

    def close(self) -> None:
        if self._agent is not None:
            try:
                self._agent.close()
            except Exception as exc:
                logger.warning("%s close failed: %s", self.label, exc)
            self._agent = None
        if self._client is not None:
            try:
                self._client.close()
            except Exception as exc:
                logger.warning("%s client close failed: %s", self.label, exc)
            self._client = None
        logger.info("%s closed", self.label)


class ThinkingAgentBridge(BaseAgentBridge):
    """Tool-capable reasoning agent — no memory, no persona."""

    def __init__(self, config: AppConfig) -> None:
        thinking = config.cursor.thinking
        super().__init__(
            config=config,
            model=thinking.model,
            setting_sources=list(thinking.setting_sources),
            label="ThinkingAgent",
        )

    def start(self) -> None:
        from kotonoha_link.cursor.prompts import build_thinking_bootstrap

        super().start(bootstrap=build_thinking_bootstrap)


class WorldModelAgentBridge(BaseAgentBridge):
    """World model + speech agent — memory retrieve, persona, no tools."""

    def __init__(
        self,
        config: AppConfig,
        *,
        memory: MemorySystem | None = None,
        session_id: str | None = None,
    ) -> None:
        wm = config.cursor.world_model
        super().__init__(
            config=config,
            model=wm.model,
            setting_sources=list(wm.setting_sources),
            label="WorldModelAgent",
        )
        self.memory = memory
        self.session_id = session_id

    def start(self) -> None:
        from kotonoha_link.cursor.prompts import build_world_model_bootstrap

        super().start(bootstrap=lambda: build_world_model_bootstrap(self.config))

    def send_with_memory(self, text: str):
        payload = text
        if self.memory is not None and self.memory.settings.enabled:
            payload = self.memory.wrap_user_message(
                text,
                session_id=self.session_id,
            )
        return self.send(payload)

    def memory_context(self, cue: str) -> str:
        if self.memory is None or not self.memory.settings.enabled:
            return ""
        return self.memory.build_context(cue, session_id=self.session_id)


class CursorAgentBridge:
    """Single-agent mode (backward compatible)."""

    def __init__(
        self,
        config: AppConfig,
        *,
        memory: MemorySystem | None = None,
        session_id: str | None = None,
    ) -> None:
        self._bridge = BaseAgentBridge(
            config=config,
            model=config.cursor.model,
            setting_sources=list(config.cursor.setting_sources),
            label="CursorAgent",
        )
        self.config = config
        self.memory = memory
        self.session_id = session_id

    def start(self) -> None:
        self._bridge.start(bootstrap=lambda: build_bootstrap_prompt(self.config))

    def send(self, text: str):
        payload = text
        if self.memory is not None and self.memory.settings.enabled:
            payload = self.memory.wrap_user_message(
                text,
                session_id=self.session_id,
            )
        return self._bridge.send(payload)

    def stream_text(self, run) -> Iterator[str]:
        yield from self._bridge.stream_text(run)

    def wait(self, run):
        return self._bridge.wait(run)

    def close(self) -> None:
        self._bridge.close()


def is_persona_bootstrap_ack(text: str) -> bool:
    return is_bootstrap_ack(text)
