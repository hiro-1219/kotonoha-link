from kotonoha_link.cursor.prompts import build_interpret_prompt, build_speak_prompt


def test_interpret_includes_vision():
    prompt = build_interpret_prompt(
        "何が見える？",
        "記憶テスト",
        perception_context="モニターが写っている",
    )
    assert "視覚情報" in prompt
    assert "モニター" in prompt


def test_speak_includes_vision():
    prompt = build_speak_prompt(
        "どう？",
        findings=None,
        direct_reply="見えるで",
        memory_context="",
        perception_context="カップが見える",
        voice_preset="琴葉 茜",
        max_spoken_chars=120,
    )
    assert "カップ" in prompt
    assert "視覚情報" in prompt
