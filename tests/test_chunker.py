from kotonoha_link.tts.chunker import TextChunker


def test_long_text_splits_by_max_chars():
    chunker = TextChunker(max_chunk_chars=10)
    chunks = chunker.add("あ" * 25)
    flushed = chunker.flush()
    all_chunks = chunks + flushed
    assert len(all_chunks) >= 2
    assert sum(len(c) for c in all_chunks) >= 20
