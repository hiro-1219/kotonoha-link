# Cursor Voice

Cursor SDK Agent と音声で会話する CLI ツールです。マイク入力を faster-whisper で文字起こしし、Agent の応答を A.I.VOICE（琴葉茜・葵）で読み上げます。

## 前提条件

- Windows（A.I.VOICE Editor API 利用）
- [A.I.VOICE](https://aivoice.jp/) + A.I.VOICE Editor（本 PC にインストール済み想定）
- [Cursor API Key](https://cursor.com/settings)
- Python 3.11+
- [uv](https://docs.astral.sh/uv/) 推奨

## セットアップ

```bash
cd cursor-voice
uv sync
copy config.example.yaml config.yaml
copy .env.example .env
```

`.env` に `CURSOR_API_KEY` を設定してください。

`config.yaml` でボイスを変更できます:

```yaml
tts:
  aivoice:
    voice_preset: "琴葉 葵"   # または "琴葉 茜"
```

## 使い方

```bash
# 環境チェック（A.I.VOICE / マイク / Whisper / API キー）
uv run cursor-voice doctor

# 動作テスト（琴葉の声が聞こえるか確認 — まずこれ）
uv run cursor-voice test

# Cursor Agent まで含めたテスト
uv run cursor-voice test --agent

# 利用可能ボイス一覧
uv run cursor-voice voices

# 会話開始（デフォルト: F9 押しながら話す）
uv run cursor-voice start
```

`start` 実行後は次の流れです:

1. 起動メッセージが順に表示される（初回は Whisper 読み込みで1〜2分）
2. 琴葉が「準備ができました」と読み上げる
3. **F9 を押しながら**話し、離すと認識 → Cursor が応答 → 読み上げ
4. ターミナルに `>> 録音中...` `>> あなた: ...` など状態が表示される

### 入力モード

| モード | 設定 | 説明 |
|--------|------|------|
| push_to_talk | `audio.input_mode: push_to_talk` | F9 等を押している間だけ録音（デフォルト） |
| vad | `audio.input_mode: vad` | 発話を自動検出（ハンズフリー） |

音声で「終了」「ストップ」と言うとセッションを終了します。

## ペルソナ・会話スタイル（琴葉姉妹）

起動時に Agent へ **音声会話用の設定** を自動注入します。

| 仕組み | 場所 | 役割 |
|--------|------|------|
| ペルソナファイル | [`prompts/voice_persona_akane.md`](prompts/voice_persona_akane.md) / [`aoi`](prompts/voice_persona_aoi.md) | 茜・葵のキャラ口調（編集可） |
| Cursor Skill | [`.cursor/skills/cursor-voice-persona/SKILL.md`](.cursor/skills/cursor-voice-persona/SKILL.md) | プロジェクトルールとして Agent に読ませる |
| 起動時ブートストラップ | `Agent.start()` 内 | 上記をセッション開始時に送信 |

`config.yaml` の `voice_preset` に応じて茜/葵のペルソナを自動選択します。

```yaml
cursor:
  setting_sources:
    - project          # .cursor/skills を Agent が参照
  persona:
    enabled: true
    akane_file: "prompts/voice_persona_akane.md"
    aoi_file: "prompts/voice_persona_aoi.md"
    max_spoken_chars: 120   # 1返答の目安文字数
```

口調や長さのルールは **Markdown を編集するだけ** で変更できます。プログラムの再ビルドは不要です（`cursor-voice start` を再起動）。

## 会話記憶（セッションをまたぐ記憶）

Complementary Learning Systems (CLS) に着想した **二重記憶** で、会話で得た情報をユーザー単位で永続化します。

| 記憶の種類 | 役割 | 例 |
|-----------|------|-----|
| エピソード記憶（海馬型） | ターン単位の生ログ | 「ユーザー: コーヒーが好き → 応答: 覚えた」 |
| 意味記憶（新皮質型） | 統合された gist | 「ユーザーはコーヒーが好き」 |

- **保存場所**: `%USERPROFILE%\.cursor-voice\memory\memory.db`（プロジェクト外・全プロジェクト共通）
- **想起**: dual モードでは World Model Agent が記憶を参照（単一 Agent モードでは Agent へ直接注入）
- **統合**: セッション終了時、および N ターンごとにエピソード → 意味記憶へ consolidation
- **忘却**: べき乗則による strength 減衰 + 低 strength の枝刈り

```yaml
memory:
  enabled: true
  store_dir: null          # null → ~/.cursor-voice/memory/
  max_episodes: 3          # 想起時に注入するエピソード数
  max_semantics: 5         # 想起時に注入する意味記憶数
  max_context_chars: 600   # 注入テキスト上限
  consolidate_every_n_turns: 10
```

```bash
# 保存済み記憶の一覧
uv run cursor-voice memory list

# すべての記憶を削除
uv run cursor-voice memory forget --all
```

## Thinking / World Model 二体構成（dual agent）

会話の破綻を防ぐため、**Thinking Agent**（推論・ツール）と **World Model Agent**（記憶・状況理解・琴葉口調の発話）を分離できます。

| 系 | Agent | 役割 |
|----|-------|------|
| 実行・推論 | Thinking Agent | コード操作・調査。ユーザー向け文面は作らない |
| 世界モデル + 発話 | World Model Agent | 記憶想起・状況解釈・Thinking への課題提示・発話 |
| 長期記憶 | MemorySystem | World Model が読み書き |

1 ターンの流れ: **解釈** → （必要なら filler 相づち + **Thinking**）→ **発話** → 記憶保存

```yaml
cursor:
  dual_agent:
    enabled: true
    filler_enabled: true      # 待ち時間に琴葉の相づち
    thinking_max_chars: 4000
  thinking:
    model: "composer-2.5"
    setting_sources: [project]
  world_model:
    model: "composer-2.5"
    setting_sources: []       # ツールは Thinking のみ
```

`dual_agent.enabled: false` で従来の単一 Agent モードに戻せます。dual モードは API 呼び出しが 1 ターン最大 3 回（解釈・Thinking・発話）になります。

## アーキテクチャ

```
マイク → faster-whisper → World Model（記憶想起・解釈）
                              ↓
                         Thinking Agent（必要時）
                              ↓
                         World Model（発話）→ A.I.VOICE → スピーカー
                              ↑
                    ~/.cursor-voice/memory/
```

（`dual_agent.enabled: false` 時は単一 Agent にフォールバック）

- TTS は A.I.VOICE Editor の `Play()` で再生（VOICEVOX 不要）
- Agent 応答はストリーミングでチャンク分割し、順次読み上げ
- VAD モードでは読み上げ中の発話で barge-in（`Stop()`）

## トラブルシューティング

| 症状 | 対処 |
|------|------|
| A.I.VOICE 接続失敗 | A.I.VOICE Editor を手動起動、`doctor` で DLL パス確認 |
| ボイスが見つからない | `cursor-voice voices` でプリセット名を確認 |
| マイクが使えない | Windows 設定 → プライバシー → マイクを許可 |
| Cursor Agent `WinError 10038` | 最新版で Windows 向けパッチ済み。`uv sync` 後に `cursor-voice test --agent` を再実行 |
| 10 分で切断 | `orchestrator.keepalive_interval_sec` で自動再接続（デフォルト 300 秒） |

## ライセンス

A.I.VOICE Editor API の利用は [公式利用規約](https://aivoice.jp/manual/editor/api.html) に従ってください。
