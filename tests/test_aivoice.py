import pytest

from kotonoha_link.tts.aivoice import AivoiceTTS


@pytest.mark.integration
def test_aivoice_list_voices():
    tts = AivoiceTTS(
        editor_dir=r"C:\Program Files\AI\AIVoice\AIVoiceEditor",
        voice_preset="琴葉 茜",
    )
    try:
        tts.connect()
        voices = tts.list_voices()
        assert any("琴葉" in voice for voice in voices)
    finally:
        tts.disconnect()
