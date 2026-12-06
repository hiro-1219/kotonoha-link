from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass

from kotonoha_link.config import AppConfig
from kotonoha_link.cursor.persona import build_bootstrap_prompt, resolve_persona_path

FILLER_AKANE = (
    "ちょっと考えてみるわ。",
    "うーん、待ってな。",
    "ええから、調べてみる。",
)
FILLER_AOI = (
    "ちょっと考えてみるね。",
    "待ってて、調べてみる。",
    "うん、確認してみる。",
)


@dataclass
class InterpretResult:
    needs_thinking: bool
    thinking_brief: str | None
    direct_reply: str | None


def pick_filler_phrase(voice_preset: str) -> str:
    if "葵" in voice_preset:
        return random.choice(FILLER_AOI)
    return random.choice(FILLER_AKANE)


def build_world_model_bootstrap(config: AppConfig) -> str | None:
    persona_prompt = build_bootstrap_prompt(config)
    if not persona_prompt:
        return None
    return f"""{persona_prompt}

## 世界モデルとしての追加役割

あなたは **世界モデル Agent** です。ユーザーとの音声会話において、状況理解・記憶の統合・発話を担います。
別の **Thinking Agent** がツール実行やコード操作を行います。あなたは Thinking の結果を受け取り、ユーザーに話す内容を決めます。

- 解釈フェーズでは JSON のみ返す（後述）
- 発話フェーズでは短い会話調の日本語のみ
- Thinking Agent の出力をそのまま読み上げない

この設定を理解したら「了解」**だけ**返してください。
"""


def build_thinking_bootstrap() -> str:
    return """\
[Thinking Agent 設定 — ユーザーには一切話さない]

あなたは **Thinking Agent** です。World Model Agent から渡される課題文（thinking_brief）だけを処理します。

- プロジェクトのツール・ファイル操作・推論を行う
- ユーザー向けの会話文は書かない
- Markdown の見出しや箇条書きは最小限。事実・結論・手順を簡潔に
- 結果は World Model が要約してユーザーに話す

この設定を理解したら「了解」**だけ**返してください。
"""


def build_interpret_prompt(
    user_text: str,
    memory_context: str,
    perception_context: str = "",
) -> str:
    memory_block = memory_context if memory_context else "（関連する記憶なし）"
    vision_block = perception_context if perception_context else "（視覚情報なし）"
    return f"""\
[解釈フェーズ — ユーザーには読み上げない]

ユーザーの発話を状況・記憶・視覚情報と合わせて解釈し、Thinking Agent が必要か判断してください。

## 記憶
{memory_block}

## 現在の視覚情報（カメラ/Gemma 4 による説明）
{vision_block}

## ユーザー発話
{user_text}

## 出力形式（JSON のみ、他の文字禁止）

```json
{{
  "needs_thinking": true,
  "thinking_brief": "Thinking Agent への課題文。コード調査・ツール実行が要る場合に詳述。不要なら null",
  "direct_reply": "雑談・挨拶など Thinking 不要時の短い返答。needs_thinking が true なら null"
}}
```

- コード・ファイル・プロジェクト・調査・実装・バグ修正 → needs_thinking: true
- 挨拶・感謝・単純な雑談・覚えているか確認 → needs_thinking: false, direct_reply を書く
- 「見て」「何が見える」等 → 視覚情報を direct_reply または thinking_brief に反映
- 視覚情報とユーザー発話が矛盾する場合はユーザー発話を優先
- 視覚情報だけで足りる場合は needs_thinking: false も可
"""


def build_speak_prompt(
    user_text: str,
    *,
    findings: str | None,
    direct_reply: str | None,
    memory_context: str,
    voice_preset: str,
    max_spoken_chars: int,
    perception_context: str = "",
) -> str:
    memory_block = memory_context if memory_context else "（関連する記憶なし）"
    vision_block = perception_context if perception_context else "（視覚情報なし）"
    if findings:
        internal = f"""## Thinking Agent の結果
{findings}"""
    elif direct_reply:
        internal = f"""## 解釈フェーズでの返答案
{direct_reply}"""
    else:
        internal = "（内部情報なし）"

    return f"""\
[発話フェーズ — これがユーザーに読み上げられる]

## 記憶
{memory_block}

## 現在の視覚情報（カメラ/Gemma 4 による説明）
{vision_block}

## ユーザー発話
{user_text}

{internal}

{voice_preset} として、1〜3文・合計{max_spoken_chars}文字程度でユーザーに話しかけて。
Markdown・箇条書き・コード・ファイルパスは禁止。会話調の自然な日本語のみ。
"""


def truncate_thinking(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "…"


_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```")
_JSON_OBJECT_RE = re.compile(r"\{[\s\S]*\}")


def parse_interpret_response(text: str) -> InterpretResult:
    cleaned = text.strip()
    payload: dict | None = None

    block = _JSON_BLOCK_RE.search(cleaned)
    if block:
        try:
            payload = json.loads(block.group(1))
        except json.JSONDecodeError:
            payload = None

    if payload is None:
        obj = _JSON_OBJECT_RE.search(cleaned)
        if obj:
            try:
                payload = json.loads(obj.group(0))
            except json.JSONDecodeError:
                payload = None

    if payload is not None:
        needs = bool(payload.get("needs_thinking", False))
        brief = payload.get("thinking_brief")
        direct = payload.get("direct_reply")
        thinking_brief = str(brief).strip() if brief else None
        direct_reply = str(direct).strip() if direct else None
        if needs and not thinking_brief:
            thinking_brief = cleaned
            direct_reply = None
        return InterpretResult(
            needs_thinking=needs,
            thinking_brief=thinking_brief,
            direct_reply=direct_reply if not needs else None,
        )

    # Fallback: treat as needing thinking with user text as brief
    return InterpretResult(
        needs_thinking=True,
        thinking_brief=cleaned,
        direct_reply=None,
    )


def world_model_persona_path(config: AppConfig):
    """Expose persona path resolution for tests."""
    return resolve_persona_path(config)
