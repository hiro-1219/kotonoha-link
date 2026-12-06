from datetime import datetime, timedelta
from unittest.mock import MagicMock

from kotonoha_link.config import AppConfig
from kotonoha_link.perception.hub import PerceptionHub
from kotonoha_link.perception.models import PerceptionFrame, PerceptionSnapshot


class MockBackend:
    model = "mock-gemma"

    def analyze(self, frame: PerceptionFrame, prompt: str) -> str:
        return f"seen from {frame.source_id}"


def test_hub_buffer_analyze(tmp_path):
    config = AppConfig()
    config.perception.enabled = True
    config.perception.trigger = "every_turn"
    hub = PerceptionHub(config)
    hub._backend = MockBackend()
    hub.buffer.push(
        b"jpeg",
        width=10,
        height=10,
        source_id="client:phone",
    )
    snap = hub.capture_and_analyze()
    assert snap.description == "seen from client:phone"
    assert hub.format_context().startswith("（")


def test_hub_ttl_reuse():
    config = AppConfig()
    config.perception.enabled = True
    config.perception.snapshot_ttl_sec = 60
    config.perception.trigger = "on_demand"
    hub = PerceptionHub(config)
    now = datetime.now()
    hub._snapshot = PerceptionSnapshot(
        frame_id="f1",
        description="cached",
        captured_at=now,
        source_id="usb:0",
        model="mock",
        prompt_used="p",
    )
    result = hub.maybe_refresh("こんにちは", now=now + timedelta(seconds=5))
    assert result is not None
    assert result.description == "cached"
