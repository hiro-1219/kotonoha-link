from __future__ import annotations

import logging
import threading
import time
from uuid import uuid4

from kotonoha_link.audio.capture import PushToTalkCapture
from kotonoha_link.config import AppConfig
from kotonoha_link.cursor.agent import CursorAgentBridge
from kotonoha_link.cursor.dual_agent import DualAgentPipeline
from kotonoha_link.memory.system import MemorySystem, memory_settings_from_config
from kotonoha_link.perception.hub import PerceptionHub, create_hub
from kotonoha_link.orchestrator.states import ConversationState
from kotonoha_link.stt.whisper import WhisperSTT
from kotonoha_link.tts.aivoice import AivoiceTTS
from kotonoha_link.tts.chunker import TextChunker
from kotonoha_link.tts.sanitizer import sanitize_for_tts

logger = logging.getLogger(__name__)

EXIT_PHRASES = ("終了", "ストップ", "stop", "exit", "quit")


class ConversationOrchestrator:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.state = ConversationState.IDLE
        self._stop_event = threading.Event()
        self._barge_in_event = threading.Event()
        self._speaking = False
        self._session_id = str(uuid4())
        self._memory: MemorySystem | None = None
        if config.memory.enabled:
            self._memory = MemorySystem(memory_settings_from_config(config))

        self.tts = AivoiceTTS(
            editor_dir=config.aivoice_editor_dir,
            voice_preset=config.tts.aivoice.voice_preset,
            host_name=config.tts.aivoice.host_name,
            auto_start_host=config.tts.aivoice.auto_start_host,
            master_control=config.tts.aivoice.master_control,
        )
        self.stt: WhisperSTT | None = None
        self._dual_agent: DualAgentPipeline | None = None
        self.agent = CursorAgentBridge(
            config,
            memory=self._memory if not config.cursor.dual_agent.enabled else None,
            session_id=self._session_id,
        )
        self._ptt: PushToTalkCapture | None = None
        self._vad = None
        self._keepalive_thread: threading.Thread | None = None
        self._perception: PerceptionHub | None = create_hub(config)
        self._perception_hotkey_listener = None

    def _wrap_with_perception(self, user_text: str, perception_ctx: str) -> str:
        if not perception_ctx:
            return user_text
        return (
            f"[視覚情報 — 参考。ユーザーには直接言及しない]\n{perception_ctx}\n\n"
            f"---\n\n{user_text}"
        )

    def run(self) -> None:
        self._stop_event.clear()
        try:
            self._run_inner()
        finally:
            if self._memory is not None:
                try:
                    created = self._memory.consolidate()
                    logger.info("Memory consolidated (%d semantic updates)", created)
                except Exception as exc:
                    logger.warning("Memory consolidation failed: %s", exc)
                self._memory.close()

    def _run_inner(self) -> None:
        self._status("A.I.VOICE Editor に接続しています...")
        self.tts.connect()
        self._status(f"音声出力 OK（{self.config.tts.aivoice.voice_preset}）")

        self._status("音声認識モデルを読み込んでいます...（初回は1〜2分かかることがあります）")
        self.stt = WhisperSTT(
            model_size=self.config.stt.model_size,
            device=self.config.stt.device,
            language=self.config.stt.language,
        )
        self._status("音声認識 OK")

        self._status("Cursor Agent を起動しています...")
        if self.config.cursor.dual_agent.enabled:
            self._dual_agent = DualAgentPipeline(
                self.config,
                memory=self._memory,
                session_id=self._session_id,
            )
            self._dual_agent.start()
            self._status("Thinking / World Model Agent を起動しました")
            if self.config.cursor.persona.enabled:
                self._status("世界モデル（琴葉ペルソナ）を適用しました")
        else:
            self.agent.start()
            if self.config.cursor.persona.enabled:
                self._status("音声会話ペルソナを適用しました")
        if self._memory is not None:
            self._status("会話記憶を有効にしました")
        if self._perception is not None:
            self._status("視覚知覚（Gemma 4）を有効にしました")
            if self.config.perception.server.enabled:
                from kotonoha_link.perception.server import start_perception_server_thread

                start_perception_server_thread(self._perception)
                port = self.config.perception.server.port
                self._status(f"Perception API :{port} で待受中")
            if self.config.perception.trigger == "hotkey":
                self._start_perception_hotkey_listener()
        self._status("Cursor Agent OK")
        self._start_keepalive()

        if self.config.audio.input_mode == "vad":
            self._run_vad_mode()
        else:
            self._run_ptt_mode()

        self._stop_keepalive()
        self._stop_perception_hotkey_listener()
        if self._dual_agent is not None:
            self._dual_agent.close()
        else:
            self.agent.close()
        self.tts.disconnect()

    def stop(self) -> None:
        self._stop_event.set()
        self.tts.stop()
        if self._ptt:
            self._ptt.stop_listener()
        if self._vad:
            self._vad.stop()

    def _run_ptt_mode(self) -> None:
        self._ptt = PushToTalkCapture(
            hotkey=self.config.audio.hotkey,
            sample_rate=self.config.audio.sample_rate,
            on_state_change=self._on_listen_state_change,
        )
        self._ptt.start_listener()
        self._set_state(ConversationState.LISTENING)
        hotkey = self.config.audio.hotkey.upper()
        print()
        print("=" * 50)
        print("  準備完了 — 会話を開始できます")
        print("=" * 50)
        print(f"  1. {hotkey} キーを押しながら話す")
        print(f"  2. キーを離すと認識 → Cursor が応答 → 読み上げ")
        print("  終了: Ctrl+C または「終了」と話す")
        print("=" * 50)
        print()
        self.tts.speak("準備ができました。キーを押しながら話しかけてください。")

        try:
            while not self._stop_event.is_set():
                self._maybe_keepalive()
                audio = self._ptt.wait_for_recording(self._stop_event)
                if audio is None:
                    continue
                if not self._handle_user_audio(audio):
                    break
        finally:
            self._ptt.stop_listener()

    def _run_vad_mode(self) -> None:
        from kotonoha_link.audio.vad import VadCapture

        self._vad = VadCapture(
            sample_rate=self.config.audio.sample_rate,
            silence_ms=self.config.audio.vad_silence_ms,
            on_state_change=self._on_listen_state_change,
        )
        self._set_state(ConversationState.LISTENING)
        print("VAD mode ready. Speak naturally. Ctrl+C to exit.")

        try:
            while not self._stop_event.is_set():
                self._maybe_keepalive()
                if self._speaking:
                    utterance = self._vad.wait_for_utterance(timeout=0.2)
                    if utterance is not None and utterance.size > 0:
                        logger.info("Barge-in detected")
                        self.tts.stop()
                        self._barge_in_event.set()
                        self._speaking = False
                    continue

                utterance = self._vad.wait_for_utterance(timeout=0.5)
                if utterance is None:
                    continue
                if not self._handle_user_audio(utterance):
                    break
                self._vad.start()
        finally:
            self._vad.stop()

    def _handle_user_audio(self, audio) -> bool:
        self._set_state(ConversationState.PROCESSING_STT)
        assert self.stt is not None
        text = self.stt.transcribe(audio, self.config.audio.sample_rate)
        if not text:
            self._status("聞き取れませんでした")
            self._speak_safe("聞き取れませんでした。")
            self._set_state(ConversationState.LISTENING)
            return True

        self._status(f"あなた: {text}")

        if self._is_exit_phrase(text):
            self._speak_safe("会話を終了します。")
            return False

        self._set_state(ConversationState.WAITING_AGENT)
        self._status("Cursor Agent が考えています...")
        try:
            perception_ctx = self._refresh_perception(text)
            self._process_agent_turn(text, perception_ctx=perception_ctx)
        except Exception as exc:
            logger.exception("Agent error")
            self._status(f"エラー: {exc}")
            self._speak_safe(f"エラーが発生しました。{exc}")
        self._set_state(ConversationState.LISTENING)
        self._status(f"{self.config.audio.hotkey.upper()} を押して次の発話")
        return True

    def _refresh_perception(self, user_text: str) -> str:
        if self._perception is None:
            return ""
        try:
            self._status("視覚情報を取得しています...")
            self._perception.maybe_refresh(user_text)
            ctx = self._perception.format_context()
            if ctx:
                self._status("視覚情報 OK")
            return ctx
        except Exception as exc:
            logger.warning("Perception failed: %s", exc)
            self._status(f"視覚取得失敗: {exc}")
            return self._perception.format_context()

    def _process_agent_turn(self, user_text: str, *, perception_ctx: str = "") -> None:
        if self._dual_agent is not None:
            self._process_dual_agent_turn(user_text, perception_ctx=perception_ctx)
            return
        self._process_single_agent_turn(
            self._wrap_with_perception(user_text, perception_ctx),
            original_user_text=user_text,
        )

    def _process_dual_agent_turn(
        self, user_text: str, *, perception_ctx: str = ""
    ) -> None:
        assert self._dual_agent is not None
        chunker = TextChunker(max_chunk_chars=self.config.orchestrator.max_chunk_chars)
        spoken_any = False
        self._barge_in_event.clear()

        def on_filler(text: str) -> None:
            self._status(f"相づち: {text}")
            self._speak_safe(text)

        def on_delta(delta: str) -> None:
            nonlocal spoken_any
            if self._barge_in_event.is_set():
                return
            for chunk in chunker.add(delta):
                spoken_any = self._speak_chunk(chunk) or spoken_any
                if self._barge_in_event.is_set():
                    break

        self._status("状況を解釈しています...")
        result = self._dual_agent.process_turn(
            user_text,
            perception_context=perception_ctx,
            on_filler=on_filler,
            on_text_delta=on_delta,
        )

        if not self._barge_in_event.is_set():
            for chunk in chunker.flush():
                spoken_any = self._speak_chunk(chunk) or spoken_any

        if result.needs_thinking and result.thinking_text:
            self._status("Thinking 完了 → 発話生成")

        if not spoken_any and not self._barge_in_event.is_set():
            self._speak_safe("応答がありませんでした。")

    def _process_single_agent_turn(
        self, user_text: str, *, original_user_text: str | None = None
    ) -> None:
        record_user_text = original_user_text or user_text
        run = self.agent.send(user_text)
        chunker = TextChunker(max_chunk_chars=self.config.orchestrator.max_chunk_chars)
        spoken_any = False
        self._barge_in_event.clear()
        assistant_parts: list[str] = []

        if self.config.orchestrator.stream_tts:
            for delta in self.agent.stream_text(run):
                assistant_parts.append(delta)
                if self._barge_in_event.is_set():
                    break
                for chunk in chunker.add(delta):
                    spoken_any = self._speak_chunk(chunk)
                    if self._barge_in_event.is_set():
                        break
            for chunk in chunker.flush():
                if self._barge_in_event.is_set():
                    break
                spoken_any = self._speak_chunk(chunk)
        else:
            result = self.agent.wait(run)
            if result.status == "error":
                raise RuntimeError(f"Agent run failed: {result.id}")
            full_text = run.text() if hasattr(run, "text") else ""
            if not full_text:
                for delta in self.agent.stream_text(run):
                    full_text += delta
            assistant_parts.append(full_text)
            for chunk in chunker.add(full_text):
                spoken_any = self._speak_chunk(chunk)
            for chunk in chunker.flush():
                spoken_any = self._speak_chunk(chunk)

        assistant_text = "".join(assistant_parts).strip()
        if self._memory is not None and assistant_text:
            self._memory.record_turn(
                session_id=self._session_id,
                user_text=record_user_text,
                assistant_text=assistant_text,
            )

        if not spoken_any and not self._barge_in_event.is_set():
            self._speak_safe("応答がありませんでした。")

    def _speak_chunk(self, chunk: str) -> bool:
        cleaned = sanitize_for_tts(chunk)
        if not cleaned:
            return False
        self._set_state(ConversationState.SPEAKING)
        self._speaking = True
        preview = cleaned if len(cleaned) <= 60 else cleaned[:60] + "..."
        self._status(f"読み上げ: {preview}")
        try:
            self.tts.speak(cleaned)
        finally:
            self._speaking = False
        return True

    def _speak_safe(self, text: str) -> None:
        try:
            self.tts.speak(text)
        except Exception as exc:
            logger.error("TTS failed: %s", exc)
            print(text)

    def _is_exit_phrase(self, text: str) -> bool:
        lowered = text.lower().strip()
        return any(phrase in lowered for phrase in EXIT_PHRASES)

    def _set_state(self, state: ConversationState) -> None:
        self.state = state
        logger.debug("State -> %s", state.name)

    def _on_listen_state_change(self, listening: bool) -> None:
        if listening:
            self._set_state(ConversationState.LISTENING)
            self._status(f"{self.config.audio.hotkey.upper()} 録音中...（離すと送信）")
        else:
            self._status("認識中...")

    def _start_keepalive(self) -> None:
        interval = self.config.orchestrator.keepalive_interval_sec
        if interval <= 0:
            return

        def loop() -> None:
            while not self._stop_event.is_set():
                time.sleep(interval)
                if self._stop_event.is_set():
                    break
                try:
                    self.tts.keepalive()
                except Exception as exc:
                    logger.warning("Keepalive failed: %s", exc)

        self._keepalive_thread = threading.Thread(target=loop, daemon=True)
        self._keepalive_thread.start()

    def _stop_keepalive(self) -> None:
        if self._keepalive_thread:
            self._keepalive_thread.join(timeout=1)
            self._keepalive_thread = None

    def _maybe_keepalive(self) -> None:
        interval = self.config.orchestrator.keepalive_interval_sec
        if interval <= 0:
            return
        if self.tts.seconds_since_activity() >= interval:
            try:
                self.tts.keepalive()
            except Exception as exc:
                logger.warning("Keepalive failed: %s", exc)

    def _start_perception_hotkey_listener(self) -> None:
        from pynput import keyboard

        hotkey = self.config.perception.hotkey.lower()

        def on_press(key) -> None:
            if self._stop_event.is_set() or self._perception is None:
                return
            name = getattr(key, "name", None) or (
                getattr(key, "char", "") or ""
            ).lower()
            if name == hotkey:
                self._perception.arm_hotkey()

        self._perception_hotkey_listener = keyboard.Listener(on_press=on_press)
        self._perception_hotkey_listener.start()

    def _stop_perception_hotkey_listener(self) -> None:
        if self._perception_hotkey_listener is not None:
            self._perception_hotkey_listener.stop()
            self._perception_hotkey_listener = None

    @staticmethod
    def _status(message: str) -> None:
        print(f">> {message}", flush=True)
