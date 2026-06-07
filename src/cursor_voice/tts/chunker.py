from __future__ import annotations


class TextChunker:
    """Buffer streaming text and emit speakable chunks."""

    def __init__(self, max_chunk_chars: int = 80) -> None:
        self.max_chunk_chars = max_chunk_chars
        self._buffer = ""

    def add(self, text: str) -> list[str]:
        if not text:
            return []
        self._buffer += text
        return self._drain(force=False)

    def flush(self) -> list[str]:
        return self._drain(force=True)

    def _drain(self, *, force: bool) -> list[str]:
        chunks: list[str] = []
        while self._buffer:
            chunk = self._take_chunk(force=force)
            if not chunk:
                break
            chunks.append(chunk)
        return chunks

    def _take_chunk(self, *, force: bool) -> str | None:
        if force:
            chunk = self._buffer.strip()
            self._buffer = ""
            return chunk or None

        boundary = self._find_boundary()
        if boundary is None:
            if len(self._buffer) >= self.max_chunk_chars:
                cut = self.max_chunk_chars
                chunk = self._buffer[:cut].strip()
                self._buffer = self._buffer[cut:]
                return chunk or None
            return None

        chunk = self._buffer[:boundary].strip()
        self._buffer = self._buffer[boundary:].lstrip()
        return chunk or None

    def _find_boundary(self) -> int | None:
        for i, char in enumerate(self._buffer):
            if char in "。！？\n":
                return i + 1
            if char in "、，" and i + 1 >= min(20, self.max_chunk_chars // 2):
                return i + 1
        return None
