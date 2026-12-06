from kotonoha_link.tts.chunker import TextChunker
from kotonoha_link.tts.sanitizer import sanitize_for_tts


def test_sanitize_removes_code_block():
    text = "Hello\n```python\nprint('x')\n```\nWorld"
    result = sanitize_for_tts(text)
    assert "print" not in result
    assert "コードブロック" in result
    assert "World" in result


def test_sanitize_inline_code():
    assert sanitize_for_tts("Use `foo` here") == "Use foo here"


def test_chunker_splits_on_sentence():
    chunker = TextChunker(max_chunk_chars=80)
    chunks = chunker.add("これはテストです。続きがあります。")
    assert len(chunks) >= 1
    assert "テスト" in chunks[0]


def test_chunker_flush_remaining():
    chunker = TextChunker(max_chunk_chars=80)
    chunker.add("短い文")
    chunks = chunker.flush()
    assert chunks == ["短い文"]
