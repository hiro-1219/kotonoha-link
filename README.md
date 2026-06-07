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

## アーキテクチャ

```
マイク → faster-whisper → Cursor SDK Agent → A.I.VOICE Editor → スピーカー
```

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
