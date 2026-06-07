from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from cursor_voice.config import get_cursor_api_key, load_config
from cursor_voice.cursor.agent import CursorAgentBridge
from cursor_voice.orchestrator.loop import ConversationOrchestrator
from cursor_voice.stt.whisper import WhisperSTT
from cursor_voice.tts.aivoice import AivoiceError, AivoiceTTS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("cursor_voice")


def cmd_start(config_path: Path | None) -> int:
    config = load_config(config_path)
    orchestrator = ConversationOrchestrator(config)
    try:
        orchestrator.run()
    except KeyboardInterrupt:
        print("\nInterrupted.")
        orchestrator.stop()
    return 0


def cmd_voices(config_path: Path | None) -> int:
    config = load_config(config_path)
    tts = AivoiceTTS(
        editor_dir=config.aivoice_editor_dir,
        voice_preset=config.tts.aivoice.voice_preset,
        host_name=config.tts.aivoice.host_name,
        auto_start_host=config.tts.aivoice.auto_start_host,
        master_control=config.tts.aivoice.master_control,
    )
    try:
        tts.connect()
        voices = tts.list_voices()
        print("Available voice presets:")
        for name in voices:
            marker = " *" if name == config.tts.aivoice.voice_preset else ""
            print(f"  - {name}{marker}")
    finally:
        tts.disconnect()
    return 0


def cmd_doctor(config_path: Path | None) -> int:
    config = load_config(config_path)
    ok = True

    def check(label: str, passed: bool, detail: str = "") -> None:
        nonlocal ok
        status = "OK" if passed else "FAIL"
        suffix = f" - {detail}" if detail else ""
        print(f"[{status}] {label}{suffix}")
        if not passed:
            ok = False

    dll = config.aivoice_editor_dir / "AI.Talk.Editor.Api.dll"
    check("A.I.VOICE API DLL", dll.is_file(), str(dll))

    try:
        tts = AivoiceTTS(
            editor_dir=config.aivoice_editor_dir,
            voice_preset=config.tts.aivoice.voice_preset,
            host_name=config.tts.aivoice.host_name,
            auto_start_host=config.tts.aivoice.auto_start_host,
        )
        tts.connect()
        voices = tts.list_voices()
        check("A.I.VOICE Editor connection", True, f"{len(voices)} voice preset(s)")
        preset_ok = config.tts.aivoice.voice_preset in voices
        check(
            f"Voice preset '{config.tts.aivoice.voice_preset}'",
            preset_ok,
            "use `cursor-voice voices` to list presets" if not preset_ok else "",
        )
        try:
            play_ms = tts.synthesis_check()
            check(
                "A.I.VOICE synthesis (Text mode)",
                play_ms > 0,
                f"GetPlayTime={play_ms}ms" if play_ms > 0 else "synthesis unavailable",
            )
        except Exception as exc:
            check("A.I.VOICE synthesis (Text mode)", False, str(exc))
        tts.disconnect()
    except AivoiceError as exc:
        check("A.I.VOICE Editor connection", False, str(exc))
    except Exception as exc:
        check("A.I.VOICE Editor connection", False, str(exc))

    from cursor_voice.audio.capture import PushToTalkCapture

    devices = PushToTalkCapture.list_input_devices()
    check("Microphone devices", len(devices) > 0, f"{len(devices)} device(s)")

    whisper_ok = WhisperSTT.check_load(model_size="tiny", device="cpu")
    check("faster-whisper load", whisper_ok)

    api_key = get_cursor_api_key()
    placeholder = api_key in {"", "your_cursor_api_key_here", "cursor_api_key_here"}
    check(
        "CURSOR_API_KEY",
        bool(api_key) and not placeholder,
        "set CURSOR_API_KEY in .env (project root) or environment"
        if not api_key or placeholder
        else "",
    )

    return 0 if ok else 1


def cmd_test(config_path: Path | None, *, with_agent: bool) -> int:
    config = load_config(config_path)

    print("=== cursor-voice 動作テスト ===")
    print()

    print("[1/2] A.I.VOICE 音声出力テスト")
    tts = AivoiceTTS(
        editor_dir=config.aivoice_editor_dir,
        voice_preset=config.tts.aivoice.voice_preset,
        host_name=config.tts.aivoice.host_name,
        auto_start_host=config.tts.aivoice.auto_start_host,
        master_control=config.tts.aivoice.master_control,
    )
    try:
        tts.connect()
        message = (
            f"cursor voice のテストです。"
            f"{config.tts.aivoice.voice_preset}の音声出力は正常です。"
        )
        print(f"  読み上げ: {message}")
        tts.speak(message)
        print("  [OK] 琴葉の声が聞こえれば音声出力は正常です")
    except AivoiceError as exc:
        print(f"  [FAIL] {exc}")
        return 1
    finally:
        tts.disconnect()

    if not with_agent:
        print()
        print("Cursor Agent も試す場合: uv run cursor-voice test --agent")
        return 0

    print()
    print("[2/2] Cursor Agent 接続テスト")
    agent = CursorAgentBridge(config)
    try:
        agent.start()
        prompt = "一言だけ「接続できました」と日本語で返してください。"
        print(f"  送信: {prompt}")
        run = agent.send(prompt)
        reply_parts: list[str] = []
        for part in agent.stream_text(run):
            reply_parts.append(part)
            print(part, end="", flush=True)
        print()
        result = agent.wait(run)
        if result.status == "error":
            print(f"  [FAIL] Agent run error: {result.id}")
            return 1
        if reply_parts:
            print("  [OK] Cursor Agent は応答しました")
        else:
            print("  [WARN] 応答テキストが空でした")
    except Exception as exc:
        print(f"  [FAIL] {exc}")
        return 1
    finally:
        agent.close()

    print()
    print("=== すべて OK — uv run cursor-voice start で会話を開始できます ===")
    return 0


def main(argv: list[str] | None = None) -> None:
    from cursor_voice.config import bootstrap_env

    bootstrap_env()
    parser = argparse.ArgumentParser(description="Cursor Voice — talk to Cursor Agent by voice")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to config.yaml (default: config.yaml or CURSOR_VOICE_CONFIG)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("start", help="Start voice conversation loop")
    sub.add_parser("doctor", help="Run environment checks")
    sub.add_parser("voices", help="List A.I.VOICE voice presets")
    test_parser = sub.add_parser("test", help="Quick test: TTS voice and optionally Cursor Agent")
    test_parser.add_argument(
        "--agent",
        action="store_true",
        help="Also test Cursor Agent (slower, uses API)",
    )

    args = parser.parse_args(argv)

    commands = {
        "start": cmd_start,
        "doctor": cmd_doctor,
        "voices": cmd_voices,
        "test": lambda p: cmd_test(p, with_agent=getattr(args, "agent", False)),
    }
    sys.exit(commands[args.command](args.config))


if __name__ == "__main__":
    main()
