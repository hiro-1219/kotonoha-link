from kotonoha_link.perception.trigger import should_capture


def test_on_demand_keyword():
    assert should_capture(
        "カメラ見て何が写ってる？",
        trigger="on_demand",
        keywords=["見て", "カメラ"],
    )


def test_on_demand_no_keyword():
    assert not should_capture(
        "こんにちは",
        trigger="on_demand",
        keywords=["見て", "カメラ"],
    )


def test_every_turn():
    assert should_capture("anything", trigger="every_turn", keywords=[])


def test_hotkey_armed():
    assert should_capture(
        "hello",
        trigger="hotkey",
        keywords=[],
        hotkey_armed=True,
    )
