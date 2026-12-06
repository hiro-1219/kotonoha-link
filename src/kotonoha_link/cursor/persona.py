from __future__ import annotations

from pathlib import Path

from kotonoha_link.config import AppConfig

VOICE_PERSONA_FILES = {
    "琴葉 茜": "akane_file",
    "琴葉 茜（蕾）": "akane_file",
    "琴葉 葵": "aoi_file",
    "琴葉 葵（蕾）": "aoi_file",
}

BOOTSTRAP_ACK = "了解"


def resolve_persona_path(config: AppConfig) -> Path | None:
    if not config.cursor.persona.enabled:
        return None

    persona = config.cursor.persona
    voice = config.tts.aivoice.voice_preset
    attr = VOICE_PERSONA_FILES.get(voice, "default_file")
    rel = getattr(persona, attr, persona.default_file)
    path = (config.workspace_path / rel).resolve()
    if path.is_file():
        return path

    fallback = (config.workspace_path / persona.default_file).resolve()
    return fallback if fallback.is_file() else None


def build_bootstrap_prompt(config: AppConfig) -> str | None:
    if not config.cursor.persona.enabled:
        return None

    path = resolve_persona_path(config)
    if path is None:
        return None

    persona_body = path.read_text(encoding="utf-8").strip()
    max_chars = config.cursor.persona.max_spoken_chars
    voice = config.tts.aivoice.voice_preset

    return f"""\
[音声会話セッション設定 — ユーザーには読み上げない]

これ以降の返答は、A.I.VOICE の「{voice}」で読み上げられます。
以下のペルソナとルールに従ってください。

{persona_body}

## 共通ルール（厳守）

- 返答は **1〜3文・合計{max_chars}文字程度** まで
- **箇条書き・番号・見出し・表・コード・Markdown は禁止**
- 会話調の自然な日本語のみ
- ユーザーが「もっと詳しく」「詳細を」と言うまで長文にしない
- ツール実行結果を報告するときも、口頭で短く要約する

この設定を理解したら「{BOOTSTRAP_ACK}」**だけ**返してください。
"""


def is_bootstrap_ack(text: str) -> bool:
    cleaned = text.strip().replace("。", "").replace(".", "")
    return cleaned == BOOTSTRAP_ACK or cleaned.startswith(BOOTSTRAP_ACK)
