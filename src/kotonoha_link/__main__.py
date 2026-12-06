from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from kotonoha_link.config import get_cursor_api_key, load_config
from kotonoha_link.cursor.agent import CursorAgentBridge
from kotonoha_link.memory.store import default_memory_dir, resolve_store_path
from kotonoha_link.memory.system import MemorySystem, memory_settings_from_config
from kotonoha_link.orchestrator.loop import ConversationOrchestrator
from kotonoha_link.stt.whisper import WhisperSTT
from kotonoha_link.tts.aivoice import AivoiceError, AivoiceTTS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("kotonoha_link")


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
            "use `kotonoha-link voices` to list presets" if not preset_ok else "",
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

    from kotonoha_link.audio.capture import PushToTalkCapture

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

    memory_dir = (
        Path(config.memory.store_dir)
        if config.memory.store_dir
        else default_memory_dir()
    )
    try:
        memory_dir.mkdir(parents=True, exist_ok=True)
        test_file = memory_dir / ".write_test"
        test_file.write_text("ok", encoding="utf-8")
        test_file.unlink()
        db_path = resolve_store_path(
            Path(config.memory.store_dir) if config.memory.store_dir else None
        )
        check(
            "Memory store",
            True,
            f"{db_path.parent} (enabled)"
            if config.memory.enabled
            else "disabled in config",
        )
    except OSError as exc:
        check("Memory store", False, str(exc))

    if config.perception.enabled:
        from kotonoha_link.perception.backends.ollama_gemma import OllamaGemmaBackend
        from kotonoha_link.perception.sources.usb_camera import UsbCameraSource

        backend = OllamaGemmaBackend(
            host=config.perception.ollama.host,
            model=config.perception.ollama.model,
            timeout_sec=config.perception.ollama.timeout_sec,
        )
        ollama_ok = backend.check_connection()
        check(
            "Ollama server",
            ollama_ok,
            config.perception.ollama.host if ollama_ok else "start Ollama",
        )
        if ollama_ok:
            model_ok = backend.has_model()
            check(
                f"Ollama model '{config.perception.ollama.model}'",
                model_ok,
                f"run: ollama pull {config.perception.ollama.model}"
                if not model_ok
                else "",
            )
        if config.perception.camera.enabled:
            cam_ok = UsbCameraSource.is_available(
                config.perception.camera.device_index
            )
            check(
                f"USB camera (index {config.perception.camera.device_index})",
                cam_ok,
            )
    else:
        check("Perception", True, "disabled in config")

    return 0 if ok else 1


def cmd_test(config_path: Path | None, *, with_agent: bool) -> int:
    config = load_config(config_path)

    print("=== kotonoha-link 動作テスト ===")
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
            f"Kotonoha Link のテストです。"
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
        print("Cursor Agent も試す場合: uv run kotonoha-link test --agent")
        return 0

    print()
    print("[2/2] Cursor Agent 接続テスト")
    if config.cursor.dual_agent.enabled:
        from kotonoha_link.cursor.dual_agent import DualAgentPipeline

        pipeline = DualAgentPipeline(
            config,
            memory=None,
            session_id="test-session",
        )
        try:
            pipeline.start()
            prompt = "一言だけ「接続できました」と日本語で返してください。"
            print(f"  送信（World Model 解釈）: {prompt}")
            deltas: list[str] = []

            def on_delta(d: str) -> None:
                deltas.append(d)
                print(d, end="", flush=True)

            result = pipeline.process_turn(
                prompt,
                on_filler=None,
                on_text_delta=on_delta,
            )
            print()
            if result.spoken_text:
                print("  [OK] Dual Agent（World Model）は応答しました")
            else:
                print("  [WARN] 応答テキストが空でした")
        except Exception as exc:
            print(f"  [FAIL] {exc}")
            return 1
        finally:
            pipeline.close()
    else:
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
    print("=== すべて OK — uv run kotonoha-link start で会話を開始できます ===")
    return 0


def cmd_perception_test_camera(config_path: Path | None) -> int:
    config = load_config(config_path)
    if not config.perception.enabled:
        print("Perception is disabled. Set perception.enabled: true in config.yaml")
        return 1
    from kotonoha_link.perception.hub import PerceptionHub

    hub = PerceptionHub(config)
    print("Capturing from USB camera and analyzing with Gemma 4 (Ollama)...")
    try:
        snap = hub.capture_and_analyze()
    except Exception as exc:
        print(f"[FAIL] {exc}")
        return 1
    print()
    print(f"Source: {snap.source_id}")
    print(f"Model:  {snap.model}")
    print(f"Time:   {snap.captured_at.isoformat()}")
    print()
    print(snap.description)
    return 0


def cmd_perception_snap(config_path: Path | None) -> int:
    import json

    config = load_config(config_path)
    if not config.perception.enabled:
        print("Perception is disabled.")
        return 1
    from kotonoha_link.perception.hub import PerceptionHub

    hub = PerceptionHub(config)
    snap = hub.latest_snapshot()
    if snap is None:
        print("No snapshot yet. Run: kotonoha-link perception test-camera")
        return 1
    print(
        json.dumps(
            {
                "frame_id": snap.frame_id,
                "source_id": snap.source_id,
                "model": snap.model,
                "captured_at": snap.captured_at.isoformat(),
                "description": snap.description,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_perception_serve(config_path: Path | None) -> int:
    config = load_config(config_path)
    if not config.perception.enabled:
        print("Perception is disabled.")
        return 1
    from kotonoha_link.perception.hub import PerceptionHub
    from kotonoha_link.perception.server import run_perception_server

    hub = PerceptionHub(config)
    port = config.perception.server.port
    print(f"Starting perception API on :{port} ...")
    run_perception_server(hub)
    return 0


def cmd_memory_list(config_path: Path | None) -> int:
    config = load_config(config_path)
    if not config.memory.enabled:
        print("Memory is disabled in config.")
        return 1
    settings = memory_settings_from_config(config)
    system = MemorySystem(settings)
    try:
        episodes = system.list_episodes()
        semantics = system.list_semantic()
        print(f"Memory store: {system.db_path}")
        print(f"Episodes: {len(episodes)}")
        for episode in episodes[:20]:
            ts = episode.timestamp.strftime("%Y-%m-%d %H:%M")
            print(f"  [{ts}] {episode.user_text[:60]}")
        if len(episodes) > 20:
            print(f"  ... and {len(episodes) - 20} more")
        print(f"Semantic memories: {len(semantics)}")
        for memory in semantics[:20]:
            print(f"  ({memory.category}) {memory.content}")
        if len(semantics) > 20:
            print(f"  ... and {len(semantics) - 20} more")
    finally:
        system.close()
    return 0


def cmd_memory_forget(config_path: Path | None, *, forget_all: bool) -> int:
    config = load_config(config_path)
    if not config.memory.enabled:
        print("Memory is disabled in config.")
        return 1
    if not forget_all:
        print("Use --all to erase all stored memories.")
        return 1
    settings = memory_settings_from_config(config)
    system = MemorySystem(settings)
    try:
        system.forget_all()
        print(f"Cleared memory store: {system.db_path}")
    finally:
        system.close()
    return 0


def main(argv: list[str] | None = None) -> None:
    from kotonoha_link.config import bootstrap_env

    bootstrap_env()
    parser = argparse.ArgumentParser(
        prog="kotonoha-link",
        description="Kotonoha Link — a Kotonoha companion with voice, memory, and vision",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to config.yaml (default: config.yaml or KOTONOHA_LINK_CONFIG)",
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

    memory_parser = sub.add_parser("memory", help="Inspect or manage conversation memory")
    memory_sub = memory_parser.add_subparsers(dest="memory_command", required=True)
    memory_sub.add_parser("list", help="List stored episodic and semantic memories")
    forget_parser = memory_sub.add_parser("forget", help="Erase stored memories")
    forget_parser.add_argument(
        "--all",
        action="store_true",
        help="Delete all memories",
    )

    perception_parser = sub.add_parser(
        "perception", help="Camera vision via Gemma 4 (Ollama)"
    )
    perception_sub = perception_parser.add_subparsers(
        dest="perception_command", required=True
    )
    perception_sub.add_parser(
        "test-camera", help="Capture USB frame and describe with Gemma 4"
    )
    perception_sub.add_parser("snap", help="Show latest perception snapshot JSON")
    perception_sub.add_parser("serve", help="Run perception HTTP API server")

    args = parser.parse_args(argv)

    if args.command == "memory":
        if args.memory_command == "list":
            sys.exit(cmd_memory_list(args.config))
        if args.memory_command == "forget":
            sys.exit(cmd_memory_forget(args.config, forget_all=args.all))
        sys.exit(1)

    if args.command == "perception":
        if args.perception_command == "test-camera":
            sys.exit(cmd_perception_test_camera(args.config))
        if args.perception_command == "snap":
            sys.exit(cmd_perception_snap(args.config))
        if args.perception_command == "serve":
            sys.exit(cmd_perception_serve(args.config))
        sys.exit(1)

    commands = {
        "start": cmd_start,
        "doctor": cmd_doctor,
        "voices": cmd_voices,
        "test": lambda p: cmd_test(p, with_agent=getattr(args, "agent", False)),
    }
    sys.exit(commands[args.command](args.config))


if __name__ == "__main__":
    main()
