import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from kotonoha_link.config import AppConfig
from kotonoha_link.perception.hub import PerceptionHub
from kotonoha_link.perception.models import PerceptionFrame
from kotonoha_link.perception.server import create_perception_app


class MockBackend:
    model = "mock-gemma"

    def analyze(self, frame: PerceptionFrame, prompt: str) -> str:
        return "remote frame analyzed"


@pytest.fixture
def client():
    config = AppConfig()
    config.perception.enabled = True
    hub = PerceptionHub(config)
    hub._backend = MockBackend()
    return TestClient(create_perception_app(hub)), hub


def _jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color="red").save(buf, format="JPEG")
    return buf.getvalue()


def test_post_frame(client):
    test_client, hub = client
    response = test_client.post(
        "/v1/perception/frames",
        files={"file": ("frame.jpg", _jpeg_bytes(), "image/jpeg")},
        data={"source_id": "client:phone", "analyze": "false"},
    )
    assert response.status_code == 200
    assert hub.buffer.peek() is not None
    assert hub.buffer.peek().source_id == "client:phone"


def test_analyze_endpoint(client):
    test_client, hub = client
    hub.buffer.push(_jpeg_bytes(), width=32, height=32, source_id="client:phone")
    response = test_client.post("/v1/perception/analyze")
    assert response.status_code == 200
    assert "remote frame analyzed" in response.json()["description"]
