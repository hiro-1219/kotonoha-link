from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from kotonoha_link.memory.models import SemanticCategory

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")
_KATAKANA_RE = re.compile(r"[\u30A0-\u30FFー]{2,}")
_KANJI_RE = re.compile(r"[\u4E00-\u9FFF]{2,}")
_HIRAGANA_RUN_RE = re.compile(r"[\u3040-\u309F]{2,}")
_QUOTED_RE = re.compile(r"[「『\"']([^」』\"']+)[」』\"']")
_CAMEL_RE = re.compile(r"\b[A-Z][a-zA-Z0-9]+\b")
_PARTICLE_SPLIT_RE = re.compile(r"[のをがはにでと、。！？\s]+")

_PREFERENCE_PATTERNS: list[tuple[re.Pattern[str], SemanticCategory]] = [
    (re.compile(r"(.+?)が好き"), "preference"),
    (re.compile(r"(.+?)が嫌い"), "preference"),
    (re.compile(r"(.+?)を使っている"), "fact"),
    (re.compile(r"(.+?)を使って"), "fact"),
    (re.compile(r"名前は(.+?)(?:です|だ|。|$)"), "person"),
    (re.compile(r"(.+?)と呼んで"), "person"),
    (re.compile(r"(.+?)してほしい"), "procedure"),
    (re.compile(r"(.+?)を覚えて"), "fact"),
    (re.compile(r"(.+?)について"), "project"),
]


@dataclass
class ExtractedGist:
    category: SemanticCategory
    content: str
    confidence: float


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text.strip())


def extract_keywords(text: str) -> list[str]:
    normalized = normalize_text(text).lower()
    seen: set[str] = set()
    keywords: list[str] = []

    def add(token: str) -> None:
        token = token.strip()
        if len(token) < 2 or token in seen:
            return
        seen.add(token)
        keywords.append(token)

    for match in _TOKEN_RE.finditer(normalized):
        add(match.group(0))
    for match in _KANJI_RE.finditer(normalized):
        add(match.group(0))
    for match in _KATAKANA_RE.finditer(normalized):
        add(match.group(0))
    for match in _HIRAGANA_RUN_RE.finditer(normalized):
        add(match.group(0))
    for part in _PARTICLE_SPLIT_RE.split(normalized):
        add(part)
    return keywords


def extract_entities(text: str) -> list[str]:
    normalized = normalize_text(text)
    seen: set[str] = set()
    entities: list[str] = []

    def add(value: str) -> None:
        value = value.strip()
        if len(value) < 2 or value in seen:
            return
        seen.add(value)
        entities.append(value)

    for match in _KATAKANA_RE.finditer(normalized):
        add(match.group(0))
    for match in _KANJI_RE.finditer(normalized):
        add(match.group(0))
    for match in _QUOTED_RE.finditer(normalized):
        add(match.group(1))
    for match in _CAMEL_RE.finditer(normalized):
        add(match.group(0))
    return entities


def normalize_content(content: str) -> str:
    return normalize_text(content).lower()


def gist_dedup_key(category: SemanticCategory, content: str) -> str:
    norm = normalize_content(content)
    if category == "preference":
        like = re.search(r"ユーザーは\s*(.+?)\s*が好き", norm)
        if like:
            obj = re.sub(r"^(やっぱり|とても|すごく)", "", like.group(1)).strip()
            return f"preference:{obj}"
        dislike = re.search(r"ユーザーは\s*(.+?)\s*が嫌い", norm)
        if dislike:
            obj = re.sub(r"^(やっぱり|とても|すごく)", "", dislike.group(1)).strip()
            return f"preference_dislike:{obj}"
    if category == "person":
        person = re.search(r"ユーザーの名前は\s*(.+)", norm)
        if person:
            return f"person:{person.group(1).strip()}"
    return f"{category}:{norm}"


def extract_gists(user_text: str, assistant_text: str = "") -> list[ExtractedGist]:
    combined = f"{user_text} {assistant_text}"
    gists: list[ExtractedGist] = []
    seen: set[tuple[str, str]] = set()

    for pattern, category in _PREFERENCE_PATTERNS:
        for match in pattern.finditer(user_text):
            raw = match.group(1).strip()
            if not raw or len(raw) > 80:
                continue
            content = _format_gist(category, raw, user_text)
            key = (category, normalize_content(content))
            if key in seen:
                continue
            seen.add(key)
            gists.append(ExtractedGist(category=category, content=content, confidence=0.6))

    if assistant_text and not gists:
        for entity in extract_entities(combined)[:3]:
            content = f"会話で {entity} について言及があった"
            key = ("fact", normalize_content(content))
            if key not in seen:
                seen.add(key)
                gists.append(
                    ExtractedGist(category="fact", content=content, confidence=0.3)
                )

    return gists


def _format_gist(category: SemanticCategory, raw: str, user_text: str) -> str:
    if category == "preference":
        if "嫌い" in user_text:
            return f"ユーザーは {raw} が嫌い"
        return f"ユーザーは {raw} が好き"
    if category == "person":
        return f"ユーザーの名前は {raw}"
    if category == "procedure":
        return f"ユーザーは {raw} してほしいと言った"
    if category == "project":
        return f"ユーザーは {raw} について話している"
    return f"ユーザーは {raw} に関する情報を話した"
