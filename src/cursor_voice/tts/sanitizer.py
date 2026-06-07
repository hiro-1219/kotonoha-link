from __future__ import annotations

import re

_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```", re.MULTILINE)
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_HEADER_RE = re.compile(r"^#{1,6}\s+", re.MULTILINE)
_BOLD_ITALIC_RE = re.compile(r"(\*\*|__|\*|_)(.*?)\1")
_BULLET_LINE_RE = re.compile(r"^[\s]*[-*•・]\s+", re.MULTILINE)
_NUMBERED_LINE_RE = re.compile(r"^[\s]*\d+[.)]\s+", re.MULTILINE)
_FILE_PATH_RE = re.compile(
    r"(?:[A-Za-z]:\\[^\s]+|(?:\./|\.\./|/)?(?:[\w.-]+/)+[\w.-]+(?:\.\w+)?)"
)


def sanitize_for_tts(text: str, *, replace_code_blocks: bool = True) -> str:
    """Strip markdown and simplify text for A.I.VOICE readout."""
    if not text.strip():
        return ""

    result = text
    if replace_code_blocks:
        result = _CODE_BLOCK_RE.sub("コードブロックがあります。", result)
    result = _INLINE_CODE_RE.sub(r"\1", result)
    result = _LINK_RE.sub(r"\1", result)
    result = _HEADER_RE.sub("", result)
    result = _BOLD_ITALIC_RE.sub(r"\2", result)
    result = _BULLET_LINE_RE.sub("", result)
    result = _NUMBERED_LINE_RE.sub("", result)
    result = _FILE_PATH_RE.sub("ファイルパス", result)
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()
