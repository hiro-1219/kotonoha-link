import base64
from unittest.mock import MagicMock, patch

import httpx

from kotonoha_link.perception.backends.ollama_gemma import OllamaGemmaBackend
from kotonoha_link.perception.models import PerceptionFrame


def test_ollama_analyze_payload():
    frame = PerceptionFrame.create(
        source_id="test",
        image_jpeg=b"fakejpeg",
        width=640,
        height=480,
    )
    backend = OllamaGemmaBackend(
        host="http://127.0.0.1:11434",
        model="gemma4:e4b",
    )
    mock_response = MagicMock()
    mock_response.json.return_value = {
        "message": {"content": "デスクとモニターが見える"}
    }
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.Client") as client_cls:
        client = MagicMock()
        client_cls.return_value.__enter__.return_value = client
        client.post.return_value = mock_response
        text = backend.analyze(frame, "説明して")

    assert text == "デスクとモニターが見える"
    call_args = client.post.call_args
    assert call_args[0][0] == "http://127.0.0.1:11434/api/chat"
    payload = call_args[1]["json"]
    assert payload["model"] == "gemma4:e4b"
    images = payload["messages"][0]["images"]
    assert base64.b64decode(images[0]) == b"fakejpeg"
