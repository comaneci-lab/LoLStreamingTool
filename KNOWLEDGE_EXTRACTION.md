# LoLStreamingTool — 知識抽出の成果

## 概要

本ドキュメントは、LoLStreamingTool プロジェクトから再利用可能な暗黙知を抽出し、体系化したものです。

抽出対象範囲:
- **ソースコード:** LoLStreamingToolv2.py（1486行）、LiveClientDataAPI.py、OBSAdpterv5.py、lib/ 配下モジュール
- **ドキュメント:** README.md、KNOWHOW.md、改善点.md
- **テスト:** tests/ 配下（5ファイル）

---

## 知識体系

### 1. KNOWLEDGE_BASE.md

**主要な再利用可能知識を 7 段階で分類**

| レベル | 件数 | 説明 | 活用場面 |
|--------|------|------|----------|
| **Observation** | 7件 | 事実・観察結果 | デバッグ、原因分析 |
| **Candidate** | — | 再利用可能性あり | —（段階的昇格待ち） |
| **Knowledge** | 8件 | 十分に検証された知識 | 実装設計・レビュー |
| **Playbook** | 6件 | 具体的な手順 | 新規機能追加・保守 |
| **Pattern** | 6件 | 汎用設計パターン | アーキテクチャ設計 |

**合計 27 項目の知識を抽出・分類**

---

#### 抽出された Observation（高信頼度）

1. **API の曖昧性**: Live Client Data API は接続エラーとゲーム終了を区別しない
2. **タイミング制約**: ChampSelect 開始直後は assignedPosition が空
3. **イベント順序未保証**: 非同期タスクが重複実行される
4. **状態変数再利用バグ**: イベント間で前回の状態を再利用（バロン/ヘラルド）
5. **設定名衝突**: モジュール間で同一変数名を使用（file_dir 等）
6. **OBS キャッシュ問題**: シーンアイテム ID キャッシュが安全ではない
7. **タスク待機なし**: GUI 終了時に非同期タスク完了を待たない

---

#### 抽出された Knowledge（設計・実装上重要）

1. **API 設計上の制限**: 呼び出し側で再試行・バックオフを実装必須
2. **Position 推定の限界**: チャンピオン選択画面進行まで確定しない
3. **イベントハンドラの危険なパターン**: 前回状態を参照するとバグになる
4. **Blocking I/O の禁止**: async ハンドラ内での同期呼び出しは全体を停止
5. **設定名前空間の汚染**: モジュール内に局所設定が必要
6. **LCU の API 不完全性**: カスタムゲームでピック/バン可能リストが空
7. **OBS のべき等性差異**: リクエスト種別で冪等性が異なる
8. **マッチアップ名導出の重複**: 3 箇所で同一ロジックが実装されている

---

#### 抽出された Playbook（具体的手順）

1. **割り当てロール検出**: ChampSelect での自分のロール確定手順
2. **対面チャンピオン取得**: 同レーン敵チャンピオンの特定手順
3. **自動承認とピック**: LCU を通じた自動化フロー
4. **録画ファイル名変更**: マッチアップ名へのリネーム手順
5. **OBS シーン切り替え**: 遅延対応を含む切り替え制御
6. **OBS 再接続**: WebSocket 再接続の段階的手順

---

#### 抽出された Pattern（汎用設計）

1. **イベント駆動ステートマシン**: GameFlow を EventID ベースで追跡
2. **非同期タスク管理**: create_task + callback + キャンセル処理
3. **ポーリング + 単調増加間隔**: 安定した周期実行
4. **スナップショット確定**: イベント時刻でのデータ固定化
5. **フォールバック戦略**: 段階的代替値と明示的ログ
6. **WebSocket 再接続**: lockfile/process fallback + 次周期再試行

---

### 2. PATTERNS.md

**実装可能な 6 つの設計パターンとコード例**

各パターンについて：
- 目的と構造図
- 実装上の要点
- 具体例（実コードの抜粋）
- 参考実装へのリンク
- エラーハンドリング・エッジケース

---

### 3. API契約と制約（KNOWLEDGE_BASE.md に統合）

#### Live Client Data API

| 項目 | 仕様 |
|------|------|
| エンドポイント | `GET https://<host>:2999/liveclientdata/allgamedata` |
| TLS検証 | 無効 |
| タイムアウト | 5秒 |
| 成功レスポンス | HTTP 200 → {activePlayer, allPlayers, events.Events, gameData} |
| 失敗 | None（区別不可） |

**制約:**
- Position 初期空
- 接続エラー ≠ ゲーム終了（実装側で区別が必要）

#### OBS WebSocket v5

| リクエスト | 冪等性 | 注意 |
|----------|--------|------|
| StartReplayBuffer | ✓ | 状態確認不要 |
| StartRecord | ✗ | 状態確認 → 条件分岐必須 |
| StopRecord | ✗ | 既停止で例外 |

**制約:**
- シーン・ソース削除時にキャッシュ無効化なし
- パス変換（\\  → /）が必須

#### LCU API

| エンドポイント | 用途 |
|---------------|------|
| /lol-matchmaking/v1/ready-check | Ready Check 監視・承認 |
| /lol-champ-select/v1/session | ChampSelect 状態取得 |
| /lol-champ-select/v1/session/actions/{id} | ホバー送信 |
| /lol-champ-select/v1/{pickable,bannable}-champion-ids | 利用可能チャンピオン |
| /lol-game-data/assets/v1/champion-summary.json | チャンピオンメタデータ |

**制約:**
- 認証: Basic `riot:{password}` (lockfile or プロセス取得)
- TLS検証: 無効
- カスタムゲーム: availability API が不完全

---

## 優先度別の実装改善

### P0 — 緊急（配信・録画に直接影響）

```
[ ] obs-async-task-completion-not-awaited
    GUI 終了時に非同期タスク完了を待つ

[ ] obs-player-position-reuse-bug
    イベント間で前回状態を参照しない（バロン/ヘラルド）

[ ] obs-api-failure-ambiguity
    API 失敗とゲーム終了の区別ロジック
```

### P1 — 高優先度（次のリリース）

```
[ ] obs-config-name-collisions
    設定変数名の namespace 分離

[ ] obs-event-ordering-not-guaranteed
    イベント順序の明示化

[ ] know-match-name-derivation-pattern
    マッチアップ名導出の共通関数化
```

### P2 — 中優先度（長期的改善）

```
[ ] know-async-blocking-io-antipattern
    Blocking I/O の asyncio.to_thread() 化

[ ] obs-obs-item-id-cache-unsafe
    OBS キャッシュの安全化

[ ] obs-pos-empty-champselect
    Position 再取得ロジックの明示
```

---

## ファイル一覧

```
LoLStreamingTool/
├─ KNOWLEDGE_BASE.md        ← API契約・イベント・データ変換・パターン・プレイブック・制限事項
├─ PATTERNS.md              ← 6つの設計パターン詳細説明
├─ KNOWLEDGE_EXTRACTION.md  ← このファイル（全体サマリー）
│
├─ LoLStreamingToolv2.py    （メイン、1486行）
├─ LiveClientDataAPI.py     （LoL API）
├─ OBSAdpterv5.py          （OBS WebSocket v5）
├─ lib/
│  ├─ LoL_record.py        （録画管理）
│  ├─ LoL_clip.py          （クリップ再生）
│  ├─ LoL_json.py          （JSON出力）
│  ├─ LoL_champ_select.py   （自動ピック）
│  ├─ LoL_AI_Comment.py    （AI実況）
│  ├─ LoL_scene_switch.py   （シーン切り替え）
│  ├─ LoL_chart.py         （チャート表示）
│  ├─ LoL_MAP_Overlay.py    （マップ隠し）
│  ├─ LoL_match_chat.py     （チャット送信）
│  └─ htc_display.py       （スプレッドシート）
└─ tests/                   （5つのテストファイル）
```

---

## 活用ガイド

### シナリオ 1: 新規機能を追加したい

1. **PATTERNS.md** で該当パターンを確認
2. **KNOWLEDGE_BASE.md** で既知の制約/API契約を確認
3. **Playbook** で実装手順を確認
4. 既存モジュール（lib/LoL_*.py）を参考実装として読む

### シナリオ 2: バグを修正したい

1. **改善点.md** で既知バグリストを確認
2. **KNOWLEDGE_BASE.md** の Observation で根本原因を確認
3. **PATTERNS.md** で正しい実装パターンを学ぶ

### シナリオ 3: リファクタリングしたい

1. **知識体系** で「データ変換が重複している」等を確認
2. **共通化候補** （改善点.md 参照）で優先順位を決定
3. **パターン** で安全なリファクタリング方法を決める

### シナリオ 4: テストを書きたい

1. **tests/** のテストパターンを参照
2. **Playbook** で normal case/edge case を確認
3. **PATTERNS.md** のエラーハンドリングを実装

---

## 知識の成長戦略

### 観測から知識への昇格

```
Observation (事実)
    ↓
(複数プロジェクト/期間で再確認)
    ↓
Candidate (再利用可能性評価)
    ↓
(設計・実装で活用確認)
    ↓
Knowledge (検証済み知識)
    ↓
(3プロジェクト以上で利用)
    ↓
Pattern (汎用設計)
```

### 新規知識の登録

新しい知識を発見したら：

1. **Observation** として KNOWLEDGE_BASE.md に記録
2. 根拠（コード場所、テストケース等）を明記
3. 信頼度（Low/Medium/High）を評価
4. 定期的に他プロジェクトでの活用を確認
5. 昇格基準を満たしたら上位レベルへ

---

## よくある質問 (FAQ)

**Q1: 設定名が衝突するときはどうする？**

A: obs-config-name-collisions を参照。現状は実行時に単一値で上書き。対策は module_id + 変数名への改名。

**Q2: API エラーを受けたらどうする？**

A: obs-api-failure-ambiguity + KNOWLEDGE_BASE の "API 契約" セクション参照。再試行ロジックとタイムアウトを実装。

**Q3: 新モジュールのイベントシグネチャは？**

A: KNOWLEDGE_BASE の "イベントハンドラシグネチャ" 参照。LoL_scene_switch.py は カスタムイベント例。

**Q4: 非同期処理で注意すべき点は？**

A: PATTERNS.md "非同期タスク管理" と "Blocking I/O の禁止" セクション。asyncio.create_task + callback が標準パターン。

**Q5: OBS 操作が失敗したときのリトライ戦略は？**

A: PATTERNS.md "WebSocket 再接続" と KNOWLEDGE_BASE の "OBS WebSocket v5" セクション。次周期での再接続が推奨。

---

## 参考資料

- **KNOWHOW.md** — 移行ノウハウ、既知の画像不足、鍵管理
- **改善点.md** — 詳細な不具合分析（P0-P2 リスト、拡張性検討）
- **README.md** — ユーザー向けドキュメント
- **tests/** — テストパターン（エッジケース実装例）

---

## 作成日

2026-12-08

作成者: Knowledge Extraction Process

