import json

from kotonoha_link.config import AppConfig
from kotonoha_link.cursor.prompts import (
    build_interpret_prompt,
    build_speak_prompt,
    build_thinking_bootstrap,
    build_world_model_bootstrap,
    parse_interpret_response,
    pick_filler_phrase,
    truncate_thinking,
)


def test_parse_interpret_json():
    raw = json.dumps(
        {
            "needs_thinking": True,
            "thinking_brief": "README を調べて",
            "direct_reply": None,
        },
        ensure_ascii=False,
    )
    result = parse_interpret_response(raw)
    assert result.needs_thinking is True
    assert result.thinking_brief == "README を調べて"
    assert result.direct_reply is None


def test_parse_interpret_casual():
    raw = json.dumps(
        {
            "needs_thinking": False,
            "thinking_brief": None,
            "direct_reply": "こんにちは",
        },
        ensure_ascii=False,
    )
    result = parse_interpret_response(raw)
    assert result.needs_thinking is False
    assert result.direct_reply == "こんにちは"


def test_build_interpret_includes_memory():
    prompt = build_interpret_prompt("こんにちは", "意味: ユーザーはコーヒーが好き")
    assert "コーヒー" in prompt
    assert "needs_thinking" in prompt


def test_build_speak_prompt_limits():
    prompt = build_speak_prompt(
        "調子どう？",
        findings="ファイルは正常です",
        direct_reply=None,
        memory_context="",
        voice_preset="琴葉 茜",
        max_spoken_chars=120,
    )
    assert "120文字" in prompt
    assert "ファイルは正常" in prompt


def test_truncate_thinking():
    long = "a" * 100
    assert len(truncate_thinking(long, 50)) == 51  # 50 + ellipsis char


def test_thinking_bootstrap_no_persona():
    assert "Thinking Agent" in build_thinking_bootstrap()
    assert "ユーザー向け" in build_thinking_bootstrap()


def test_world_model_bootstrap(tmp_path):
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "voice_persona_akane.md").write_text(
        "関西弁", encoding="utf-8"
    )
    config = AppConfig()
    config.cursor.workspace = str(tmp_path)
    config.tts.aivoice.voice_preset = "琴葉 茜"
    prompt = build_world_model_bootstrap(config)
    assert prompt is not None
    assert "世界モデル" in prompt
    assert "関西弁" in prompt


def test_pick_filler_by_voice():
    assert pick_filler_phrase("琴葉 茜") in (
        "ちょっと考えてみるわ。",
        "うーん、待ってな。",
        "ええから、調べてみる。",
    )
    assert pick_filler_phrase("琴葉 葵") in (
        "ちょっと考えてみるね。",
        "待ってて、調べてみる。",
        "うん、確認してみる。",
    )
