# LoLStreamingTool Knowledge Base

再利用可能な知識を体系化したドキュメント。  
実装変更を検討する際は、まずこのナレッジベースで該当知識を確認してください。

---

## 目次

1. [API契約](#api契約)
2. [イベント駆動](#イベント駆動)
3. [LoL固有の仕様](#lol固有の仕様)
4. [データ変換](#データ変換)
5. [パターン](#パターン)
6. [プレイブック](#プレイブック)
7. [既知の制限事項](#既知の制限事項)

---

## API契約

### Live Client Data API

**エンドポイント:** `GET https://<host>:2999/liveclientdata/allgamedata`

#### GetApiData() — 重要な制限

```
- TLS検証: 無効
- タイムアウト: 5秒
- 成功: HTTP 200 → JSON {activePlayer, allPlayers, events.Events, gameData}
- 失敗: 接続エラー, タイムアウト, 其他HTTP → None を返す
```

**重要な課題:** 接続エラーとゲーム終了の区別ができない

- GetApiData() は両者とも None を返す
- 現在の実装: 3回連続 None でゲーム終了と判定
- 副作用: 一時的なネットワーク遅延が誤認識される可能性

**対策:** 呼び出し側で再試行・バックオフを実装。可能であれば HTTP ステータスコードを保持。

---

#### LoadGameInfo() — Position推定の限界

```python
# activePlayer から自プレイヤー情報を取得
player_summonerName = activePlayer['riotId']
player_team = player['team']           # ORDER or CHAOS
player_position = player['position']   # TOP, JUNGLE, MIDDLE, BOTTOM, UTILITY (または空)
```

**重要な制約:** `assignedPosition` は ChampSelect 開始直後の最初の取得では空

- API 仕様ではなく、ゲーム側の遅延
- 観測値: ChampSelect開始から 1〜5秒後に値が入る
- 現在の対応: position が空なら "TOP" に仮置き

**影響を受ける処理:**
- マッチアップ名導出（対面チャンピオン検出）
- チャート表示（レーン別表示の場合）
- 自動ピック（ロール特定）

**推奨:** Position依存の処理は遅延実行を検討。再取得ロジックを用意。

---

#### Player 検索メソッド

| メソッド | 入力 | 返す値 | 用途 |
|---------|------|--------|------|
| GetPlyerByName(riotId) | Riot ID (GameName#Tag) | player オブジェクト | LoL_json, LoL_record |
| GetPlyerBriotIdGameName(name) | riotIdGameName or summonerName | player オブジェクト | LoL_champ_select |

**重要:** Riot ID と legacy summonerName の両対応が必要。チーム別フィルタは allPlayers['team'] で実施。

---

### OBS WebSocket v5

**接続:** `ReqClient(host, port, password)`  
**リクエスト形式:** `ws.base_client.req(request_name, payload_dict)`

#### 重要なべき等性の差異

| リクエスト | 冪等性 | 実装上の注意 |
|-----------|--------|------------|
| StartReplayBuffer | ✓ 既起動なら成功 | 状態確認不要 |
| GetReplayBufferStatus | — | 状態確認用 |
| StartRecord | ✗ 重複呼び出しで失敗 | 状態確認 → 条件分岐が必須 |
| StopRecord | ✗ 既停止で例外 | 状態確認 → 条件分岐が必須 |

**ファイルパス処理:** Windows バックスラッシュ → フォワードスラッシュに変換してから OBS へ送信

```python
normalized_path = movie_file_path.replace('\\', '/')  # Windows → OBS
SetInputSettings(inputName, {"local_file": normalized_path}, overlay=True)
```

#### シーンアイテムIDキャッシュの問題

現状: シーン全体で ID キャッシュを共有  
**危険:**
- 複数シーンで同名ソースが存在: 別シーンの ID を返す可能性
- アイテム削除後: キャッシュが無効化されず参照エラー
- アイテム再作成: 新 ID を取得できず失敗

**対策:** シーン単位でキャッシュ、または都度 GetSceneItemId() を呼び出し

---

### LCU API (League Client Update)

**認証:** Basic Auth `riot:{password}` (password は lockfile から取得)  
**TLS検証:** 無効  
**タイムアウト:** 5秒  
**成功状態:** HTTP 200/204

#### Ready Check

```
GET /lol-matchmaking/v1/ready-check
返: {state: "InProgress"|"Accepted"|"Declined", playerResponse: bool}

POST /lol-matchmaking/v1/ready-check/accept
→ 1度だけ送信（重複送信の影響は不明）
```

#### ChampSelect Session

```
GET /lol-champ-select/v1/session
返: {
  localPlayerCellId,
  myTeam: [{cellId, championId, assignedPosition, ...}],
  actions: [[{actorCellId, type, championId, isInProgress, ...}]],
  bans: {myTeamBans: [], theirTeamBans: []}
}
```

**重要:** `assignedPosition` は `myTeam[local].assignedPosition` から取得  
ChampSelect 初期段階では空。

#### Pick/Ban Availability

```
GET /lol-champ-select/v1/pickable-champion-ids  → [ID, ...]
GET /lol-champ-select/v1/bannable-champion-ids  → [ID, ...]
```

**既知の制限:** カスタムゲームではリストが空または不完全

**対策:** 全チャンピオンリスト - (既BAN + 既ピック) を代替リストとして使用

---

## イベント駆動

### イベント実行フロー

```
onStart (全モジュール順番実行)
  ↓
onLoop (非同期タスク化, 重複実行あり)
onKill / onDeath / onAssist (イベント駆動, 非同期)
  ↓
onEnd (全モジュール順番実行)
  ↓
onNewGameDetected (即座に実行, 旧終了処理キャンセル)
  ↓
onStopRequested (ユーザー停止 or 終了時)
  ↓
onClose (シャットダウン時)
```

### 重要な制約

**1. onStart → onEnd の間でデータ参照**

- onStart で player_name 等を局所変数に保存
- onEnd でその値を参照するモジュールが存在
- もし onEnd 前に lolapi.reset() が呼ばれると参照エラー

**現状:** main loop は onEnd 予約後に reset() を呼ぶため、イベント側では前回ショットが参照可能  
**危険:** この順序は明示的に保証されておらず、将来の変更で破壊される可能性

---

**2. 順序が保証されない実行**

```python
# NG: onLoop が終わる前に onKill が実行される可能性
create_task(onLoop(...))
create_task(onKill(...))  # 同時に実行開始
```

**副作用:**
- 外部 API (Groq, Google Sheets) の同期呼び出しが長いと onLoop 全体が遅延
- 状態変数の競合（2つのイベントが同じ変数を更新）

---

**3. ブロッキング I/O による全体停止**

```python
# 現在の実装内で発見されたブロッキング呼び出し
time.sleep(5)                          # LoL_clip, LoL_AI_Comment
requests.get(..., timeout=5)           # LCU API, Google Sheets
google_sheets.fetch()                  # htc_display (同期呼び出し)
obsadpt.StopRecord()                   # OBS WebSocket (同期)
```

**影響:** asyncio ループが停止 → 次の onLoop/onKill 実行が最大 5秒以上遅延

---

### イベントハンドラシグネチャ

**ゲームイベント:**
```python
async def onStart(self, obsadpt, lolapi, current_game_state, current_player_data): pass
async def onLoop(self, obsadpt, lolapi, current_game_state, current_player_data): pass
async def onKill(self, obsadpt, lolapi, current_game_state, current_player_data, event): pass
async def onDeath(self, obsadpt, lolapi, current_game_state, current_player_data, event): pass
async def onAssist(self, obsadpt, lolapi, current_game_state, current_player_data, event): pass
async def onEnd(self, obsadpt, lolapi, current_game_state, current_player_data): pass
async def onNewGameDetected(self, obsadpt, lolapi, current_game_state, current_player_data): pass
async def onStopRequested(self, obsadpt, lolapi, current_game_state, current_player_data): pass
async def onClose(self, obsadpt, lolapi, current_game_state, current_player_data): pass
```

**カスタムイベント (LoL_scene_switch only):**
```python
async def onApiUpdate(self, obsadpt, api_available, new_events, failure_count): pass
```

---

## LoL固有の仕様

### Position の振る舞い

| 時期 | assignedPosition | 信頼度 | 用途 |
|-----|-----------------|--------|------|
| ChampSelect開始直後 | (空) | 低 | — |
| ChampSelect中 | TOP/JUNGLE/MIDDLE/BOTTOM/UTILITY | 高 | 対面検出、自動ピック |
| ゲーム中 | TOP/JUNGLE/MIDDLE/BOTTOM/UTILITY | 高 | マッチアップ記録 |

**推奨:** ChampSelect初期は TOP に仮置き、その旨をログ出力

---

### Team フィールド

```python
# API レスポンス
"team": "ORDER" or "CHAOS"

# 対面検索
enemy_team = "CHAOS" if team == "ORDER" else "ORDER"
opponents = [p for p in allPlayers if p['team'] == enemy_team and p['position'] == my_position]
```

---

### イベント型の判定

```python
# API イベント
EventName: "ChampionKill" → type: Kill
EventName: "TurretKilled" → type: Objective
EventName: "DragonKill" → type: Objective
EventName: "BaronAscendedHerald" → type: Objective
EventName: "GameEnd" → type: GameEnd
```

**問題:** バロン/ヘラルド判定で team フィールドを設定していないコードパスあり  
（前回ループの team 値が再利用される可能性）

---

### チャンピオン情報

```python
# LCU の ChampionSummary
{
  "id": 1,
  "name": "Annie",
  "alias": "Annie"
}

# 正規化: 小文字、スペース削除、句読点削除
normalize("Annie") == "annie"
normalize("Miss Fortune") == "missfortune"
normalize("Nunu & Willump") == "nununwillump"
```

---

## データ変換

### マッチアップ名導出

**パターン:** `{自チャンピオン}vs{対面チャンピオン}`

```python
def get_matchup_name(lolapi):
    # 自プレイヤーのポジション取得
    my_position = lolapi.player_position  # TOP/JUNGLE/... (空の可能性)
    if not my_position:
        my_position = "TOP"  # 仮置き、ログ出力
    
    # 自チャンピオン
    my_champ = lolapi.player.championName  # e.g. "Fiora"
    
    # 対面チャンピオン検索
    all_players = lolapi.GetAllPlayers()
    opponents = [p for p in all_players 
                 if p['position'] == my_position 
                 and p['team'] != lolapi.player_team]
    
    if opponents:
        enemy_champ = opponents[0]['championName']
    else:
        enemy_champ = "Unknown"  # ログ出力
    
    return f"{my_champ}vs{enemy_champ}"
```

**実装場所:** LoL_record.py:48-62, LoL_clip.py:74-82, LoL_json.py:47-62

**微細な差異:**
- position 空時の処理順序
- 対面検出失敗時の例外ハンドリング
- 一時的な API 不完全性への対応

---

### チームゴールド計算

```python
# item_list.csv から価格を取得
def calc_team_gold(allPlayers, item_prices):
    team_gold = {"ORDER": 0, "CHAOS": 0}
    
    for player in allPlayers:
        player_gold = 0
        for item in player.get('items', []):
            item_id = item.get('itemId')
            count = item.get('count', 1)
            if item_id in item_prices:
                player_gold += item_prices[item_id] * count
            else:
                # 未知のアイテム: 0 または警告
                pass
        team_gold[player['team']] += player_gold
    
    return team_gold
```

**重要:** 推定値であり、実際の獲得ゴールド ≠ 推定総額

**既知の差異:** LoL_topbar.py:288 では個数乗算をスキップしている

---

## パターン

### パターン: イベント駆動ステートマシン

```
State: Idle
  ↓ (GameStart イベント or API 完全化)
State: InGame
  ↓ (3x API失敗 or GameEnd イベント)
State: PostGame
  ↓ (ユーザー確認 or 次ゲーム開始)
State: Idle
```

**実装上の要点:**
- 各状態で到着するイベントのみ処理
- 状態内でスナップショット確定 → 通知 → 初期化の順序
- 状態遷移の監視は EventID ベース

**参照:** LoLStreamingToolv2.py:1000-1300

---

### パターン: ポーリング + 単調増加間隔

```python
async def polling_loop(interval):
    while running:
        next_time = loop.time() + interval
        try:
            # 処理
            await some_async_work()
        except Exception as e:
            logging.error(e)
        finally:
            # 次実行まで待機
            wait_time = max(0, next_time - loop.time())
            await asyncio.sleep(wait_time)
```

**利点:** 処理が短くても長くても、ポーリング間隔が一定

**応用:** LCU ポーリング、AI 解説周期、チャート更新

---

### パターン: Snapshot確定

```python
# イベント発生時刻
snapshot = {
    'player_name': lolapi.player_name,
    'champion': lolapi.player.championName,
    'timestamp': datetime.now()
}

# 後続処理で API が上書きされても、イベントハンドラは snapshot を参照
async def on_event(event, snapshot):
    # 非同期処理（遅延あり）
    await asyncio.sleep(5)
    # snapshot は古いが、イベント当時のデータ
    write_file(snapshot)
```

**参照:** LoL_json.py:onEnd

---

### パターン: データ欠損時フォールバック

```python
# Level 1: 優先値を取得
value = api.get_primary_value()

# Level 2: 失敗時の代替値
if not value:
    value = api.get_fallback_value()
    logging.warning(f"Primary unavailable, using fallback: {value}")

# Level 3: 代替値も無い場合のデフォルト
if not value:
    value = "DEFAULT_VALUE"
    logging.error("All sources exhausted, using default")
```

**具体例:**
- Position 空 → "TOP"
- 対面見つからず → "Unknown"
- API エラー → 前回キャッシュ値

---

## プレイブック

### PB-1: 割り当てロール検出

**目的:** ChampSelect で自分のロール（TOP/JUNGLE/MIDDLE/BOTTOM/UTILITY）を確定させる

**手順:**

1. GameFlow 監視して ChampSelect フェーズ確認
2. `lolapi.GetActivePlayer()` で activePlayer 取得
3. `activePlayer['riotId']` で `GetPlyerByName()` 検索
4. 戻り値の `assignedPosition` を確認
5. 空の場合: **500ms〜1s待機後リトライ** (通常1〜3回で成功)
6. チャンピオン選択画面が進むと position は確定

**実装例:**
```python
async def detect_role(lolapi, max_retries=5):
    for attempt in range(max_retries):
        player = lolapi.GetPlyerByName(lolapi.player_summonerName)
        if player and player.get('position'):
            return player['position']
        await asyncio.sleep(0.5)
    return "TOP"  # Fallback
```

**参照:** LoL_json.py:26-45, test_champ_select.py

---

### PB-2: 対面チャンピオン取得

**目的:** 自分と同じレーンの敵チャンピオン名を取得

**手順:**

1. 自プレイヤーの position を取得（上記 PB-1 参照）
2. `lolapi.GetAllPlayers()` で全プレイヤー取得
3. フィルタ条件: `position == 自position AND team == 敵team`
4. 結果が1件以上: `championName` を抽出
5. 結果が0件: `"Unknown"` をデフォルト値
6. 複数件: 最初の1件を採用（通常は1件のはず）、ログ出力

**実装例:**
```python
def get_opponent_champion(lolapi):
    position = lolapi.player_position or "TOP"
    all_players = lolapi.GetAllPlayers() or []
    
    opponents = [
        p for p in all_players
        if p.get('position') == position and p['team'] != lolapi.player_team
    ]
    
    if opponents:
        return opponents[0]['championName']
    else:
        logging.warning(f"No opponent found for {position}")
        return "Unknown"
```

**参照:** LoL_record.py:48-62, LoL_clip.py:74-82, LoL_json.py:47-62

---

### PB-3: 自動承認とチャンピオンピック

**目的:** LCU を通じて Ready Check 承認と ChampSelect 自動化

**手順:**

1. LCU ポーリング開始: `GET /lol-matchmaking/v1/ready-check`
2. 状態が "InProgress" になるまで待機
3. Ready Check 承認: `POST /lol-matchmaking/v1/ready-check/accept` **（1度だけ）**
4. ChampSelect Session 取得: `GET /lol-champ-select/v1/session`
5. `localPlayerCellId` から自分の `assignedPosition` 確認
6. 自ターン前: チャンピオンホバー実行
   - `GET /lol-champ-select/v1/pickable-champion-ids` で利用可能リスト取得
   - 利用不可: 既BAN + 他選手ピック分を除外した全リストを使用
7. ホバー実行: `PATCH /lol-champ-select/v1/session/actions/{actionId}` with `{"championId": ID}`
8. **ホバーのみ**（確定/ロックは実装しない）

**重要:** 通常ゲームではポーリング間隔 1秒; カスタムゲームでは availability API が不完全

**参照:** lib/LoL_champ_select.py:138-220

---

### PB-4: 録画ファイル名変更

**目的:** OBS 録画を「チャンピオンvs対面_タイムスタンプ.mp4」にリネーム

**手順:**

1. onStart: `obsadpt.StartRecord()` で録画開始
2. 開始時に自チャンピオン＆対面を導出（PB-2参照）して保存
3. onEnd: `obsadpt.StopRecord()` で outputPath 取得
4. ファイル名構築:
   ```
   file_prefix + 自Champ + "vs" + 敵Champ + "_" + timestamp + ".mp4"
   ```
5. **5秒待機** (OBS ファイル書き込み完了待ち)
6. `os.rename()` で新ファイル名に変更
7. リネーム失敗時: 警告出力、元ファイル名のまま終了

**危険:** snapshot確定とリネーム完了の間にゲーム終了を検知したら即停止（ファイルアクセス競合回避）

**参照:** LoL_record.py:62-96, tests/test_migration.py

---

### PB-5: OBS シーン切り替え (遅延対応)

**目的:** ゲーム開始/終了時に OBS シーンを自動切り替え（オプション遅延）

**手順:**

1. 開始トリガー選択:
   - `api`: GetApiData 成功時
   - `event`: GameStart イベント
2. 開始検知: `scene_start_name` にシーン切り替え
3. 終了トリガー選択:
   - `api`: 連続3回 GetApiData 失敗時
   - `event`: GameEnd イベント
4. 終了検知: `scene_end_delay` 秒待機
5. 待機完了: `scene_end_name` にシーン切り替え
6. 途中でゲーム開始検知:
   - 旧終了シーン切り替え予約をキャンセル
   - 新ゲーム開始トリガー発火
7. ユーザー停止:
   - 予約済み切り替えタスクをキャンセル

**重要:** 開始・終了トリガーは独立。api選択でも初回 GetApiData 失敗時は切り替えない。

**参照:** lib/LoL_scene_switch.py:71-150, tests/test_migration.py

---

### PB-6: OBS 再接続

**目的:** OBS WebSocket v5 への接続確立・エラーハンドリング

**手順:**

1. initialize() で `OBSAdpter(host, port, password).connect()` 呼び出し
2. connect() 内部:
   ```python
   self.ws = ReqClient(host, port, password)
   ```
3. 接続失敗時: 例外 → `self.ws = None`, メッセージ出力
4. 操作前: `if self.ws is None:` チェック（確認なしなら例外）
5. 操作失敗時: 例外ログ → 失敗を呼び出し元に通知
6. 再接続:
   - GUI ユーザー操作で restart (ハード再試行)
   - または 次回 initialize() でリセット

**重要:** 自動再接続ループはない。ユーザーが GUI で再起動を要求する必要がある。

**参照:** OBSAdpterv5.py:14-33, LoLStreamingToolv2.py startup

---

## 既知の制限事項

### Level: Critical (High) — 配信・録画に影響

| ID | 問題 | 影響 | 対応 |
|----|------|------|------|
| obs-api-failure-ambiguity | API失敗とゲーム終了の区別不可 | ゲーム終了誤認識 → 録画途中停止 | HTTP ステータス保持 + リトライ |
| obs-event-ordering-not-guaranteed | イベント順序未保証 | 状態更新タイミングのずれ → バグ | スナップショット確定 + 順序明示 |
| obs-async-task-completion-not-awaited | 非同期タスク完了を待たない | ファイルリネーム中に app 終了 → 破損 | GUI 終了時の task gather + await |
| obs-player-position-reuse-bug | 状態変数の再利用 (バロン) | チームミスカウント | 毎回イベント引数から state 取得 |

### Level: Medium — 設定・表示の正確性

| ID | 問題 | 影響 | 対応 |
|----|------|------|------|
| obs-config-name-collisions | 設定変数名衝突 | 複数モジュールが同一値で上書き | module_id + 変数名に改名 |
| obs-obs-item-id-cache-unsafe | OBS キャッシュ無効化なし | 別シーン ID 返却 → 表示エラー | シーン単位キャッシュ or 都度取得 |
| know-match-name-derivation-pattern | 対面検出の実装重複 | 保守性低 + 差異発生 | 共通関数に統一 |

### Level: Low — 将来への懸念

| ID | 問題 | 影響 | 対応 |
|----|------|------|------|
| obs-pos-empty-champselect | Position 初期空 | マッチアップ記録の遅延 | 再取得ロジック明示 |
| know-async-blocking-io-antipattern | 同期 I/O による全体停止 | 周期遅延（遅延の蓄積） | asyncio.to_thread() 化 |

---

## 推奨される実装変更の優先順位

1. **P0 — 即時対応**
   - obs-async-task-completion-not-awaited (GUI 終了時の正常終了)
   - obs-player-position-reuse-bug (バロン/ヘラルド チーム誤認識)

2. **P1 — 次回リリース**
   - obs-config-name-collisions (設定名前衝間の解消)
   - obs-event-ordering-not-guaranteed (スナップショット確定の明示)

3. **P2 — 長期的**
   - know-async-blocking-io-antipattern (async 化)
   - obs-obs-item-id-cache-unsafe (キャッシュの安全化)

---

## 参考資料

- **KNOWHOW.md** — 移行時のノウハウ、既知の画像不足等
- **改善点.md** — 詳細な分析（P0-P2 リスト、拡張性検討）
- **test/*** — テストパターン（エッジケース実装例）

