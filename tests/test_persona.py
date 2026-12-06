from pathlib import Path

from kotonoha_link.config import AppConfig
from kotonoha_link.cursor.persona import build_bootstrap_prompt, resolve_persona_path


def test_resolve_persona_akane(tmp_path: Path):
    (tmp_path / "prompts").mkdir()
    akane = tmp_path / "prompts" / "voice_persona_akane.md"
    akane.write_text("茜", encoding="utf-8")
    config = AppConfig()
    config.cursor.workspace = str(tmp_path)
    config.tts.aivoice.voice_preset = "琴葉 茜"
    assert resolve_persona_path(config) == akane.resolve()


def test_bootstrap_contains_rules(tmp_path: Path):
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "voice_persona_akane.md").write_text(
        "関西弁で話す", encoding="utf-8"
    )
    config = AppConfig()
    config.cursor.workspace = str(tmp_path)
    config.tts.aivoice.voice_preset = "琴葉 茜"
    prompt = build_bootstrap_prompt(config)
    assert prompt is not None
    assert "関西弁で話す" in prompt
    assert "120文字" in prompt
    assert "箇条書き" in prompt
