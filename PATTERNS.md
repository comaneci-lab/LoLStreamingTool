# Design Patterns — LoLStreamingTool

再利用可能な設計パターンと実装例

---

## 目次

1. [イベント駆動ステートマシン](#イベント駆動ステートマシン)
2. [非同期タスク管理](#非同期タスク管理)
3. [ポーリング + 単調増加間隔](#ポーリング--単調増加間隔)
4. [スナップショット確定](#スナップショット確定)
5. [フォールバック戦略](#フォールバック戦略)
6. [WebSocket再接続](#websocket再接続)

---

## イベント駆動ステートマシン

### 目的

ゲームのライフサイクルを明確な状態遷移で管理。複数モジュール間の状態共有を単一責任で制御。

### パターン

```
┌─────────────────────────────────────┐
│          Idle / Init                │
├─────────────────────────────────────┤
│ - API ポーリング開始                 │
│ - 試合検出待機                       │
└──────────────┬──────────────────────┘
               │
      (GameStart イベント
        OR API 完全化)
               │
               ▼
┌─────────────────────────────────────┐
│          InGame                      │
├─────────────────────────────────────┤
│ - onStart 通知（全モジュール）      │
│ - onLoop 周期実行                   │
│ - イベント（onKill等）実行          │
│ - スナップショット更新              │
└──────────────┬──────────────────────┘
               │
     (3x API失敗
      OR GameEnd イベント)
               │
               ▼
┌─────────────────────────────────────┐
│          PostGame                    │
├─────────────────────────────────────┤
│ - onEnd 通知（全モジュール）         │
│ - ファイル出力・リネーム            │
│ - 非同期タスク待機                   │
└──────────────┬──────────────────────┘
               │
  (ユーザー確認 OR 次ゲーム開始)
               │
               ▼
         (Idle へ)
```

### 実装上の要点

1. **状態の一元管理**
   ```python
   game_state = {
       "status": "idle",  # idle | in_game | post_game
       "event_id": -1,
       "snapshot": None,
       "start_time": None,
   }
   ```

2. **状態遷移の明示**
   ```python
   async def update_game_state(game_state, lolapi):
       # 状態に応じた処理
       if game_state["status"] == "idle":
           if api_has_game_data(lolapi):
               game_state["status"] = "in_game"
               await notify_onstart(...)
       elif game_state["status"] == "in_game":
           if api_lost_for_3_times():
               game_state["status"] = "post_game"
               game_state["snapshot"] = lolapi.snapshot()
               await notify_onend(...)
   ```

3. **スナップショット確定のタイミング**
   - 状態遷移時にのみ確定
   - 後続の API 更新で上書きされない

### 参考実装

- **Main Loop:** LoLStreamingToolv2.py:1000-1300
- **State Management:** lib/LoL_record.py:start/end handlers
- **Test:** tests/test_migration.py

---

## 非同期タスク管理

### 目的

長時間実行・ネットワーク I/O を非ブロッキングで実行。キャンセル・エラーハンドリング・完了待機を安全に。

### パターン

```python
# 1. タスク作成
task = asyncio.create_task(long_operation())

# 2. 完了通知コールバック
def on_task_done(t):
    if t.cancelled():
        logging.info("Task cancelled")
        return
    
    exc = t.exception()
    if exc:
        logging.error("Task failed", exc_info=exc)
    else:
        result = t.result()
        logging.info(f"Task completed: {result}")

task.add_done_callback(on_task_done)

# 3. キャンセル（後で必要になったら）
task.cancel()

# 4. 複数タスク待機
all_tasks = {task1, task2, task3}
done, pending = await asyncio.wait(
    all_tasks,
    timeout=10,
    return_when=asyncio.ALL_COMPLETED
)
```

### 具体例: 録画ファイルリネーム

```python
class RecordManager:
    def __init__(self):
        self.rename_tasks = set()
    
    async def on_end(self, obsadpt, lolapi):
        # 1. 録画停止
        filename = obsadpt.StopRecord()
        
        # 2. リネーム処理（非同期タスク化）
        names = self._get_matchup_names(lolapi)
        task = asyncio.create_task(
            self._rename_recording(filename, names)
        )
        
        # 3. 完了・エラー追跡
        self.rename_tasks.add(task)
        task.add_done_callback(self._report_task_error)
        task.add_done_callback(self.rename_tasks.discard)
    
    async def on_close(self):
        # 4. 終了時に全タスク待機
        if self.rename_tasks:
            await asyncio.gather(*self.rename_tasks, return_exceptions=True)

    @staticmethod
    def _report_task_error(task):
        if not task.cancelled():
            exc = task.exception()
            if exc:
                logging.error("Rename failed", exc_info=exc)
    
    async def _rename_recording(self, filename, names):
        await asyncio.sleep(5)  # OBS ファイル書き込み待ち
        # リネーム処理...
```

### エラーハンドリングのパターン

```python
# NG: 例外を握りつぶす
try:
    result = await some_operation()
except:
    pass  # エラー無視

# OK: ログ記録 + 呼び出し元に伝える
try:
    result = await some_operation()
except asyncio.CancelledError:
    logging.info("Operation cancelled")
    raise  # CancelledError は再スロー
except Exception as e:
    logging.error("Operation failed", exc_info=e)
    raise  # 呼び出し元で再試行判定
```

### 参考実装

- **基本パターン:** LoL_record.py:97-105
- **複数タスク:** LoL_clip.py:129-150
- **終了時待機:** LoLStreamingToolv2.py:1247-1260

---

## ポーリング + 単調増加間隔

### 目的

API ポーリングやイベント監視を一定間隔で実行。処理の長短に関わらず、次実行時刻を安定させる。

### パターン

```python
async def polling_loop(config, callback, timeout=None):
    start_time = asyncio.get_running_loop().time()
    interval = float(config.get('poll_interval', 1.0))
    
    while running:
        # 次実行時刻を先に計算
        next_time = start_time + (elapsed_cycles + 1) * interval
        
        try:
            # 処理実行
            result = await callback()
            
        except asyncio.CancelledError:
            logging.info("Polling loop cancelled")
            break
        except Exception as e:
            logging.error(f"Polling error: {e}")
        
        finally:
            # 次実行まで待機
            now = asyncio.get_running_loop().time()
            wait_time = max(0, next_time - now)
            
            if wait_time > 0:
                await asyncio.sleep(wait_time)
            
            elapsed_cycles += 1
```

### 利点

1. **安定した周期:** 処理時間に左右されない
2. **ドリフト防止:** 長時間実行時に遅延が蓄積しない
3. **キャンセル対応:** `await asyncio.sleep()` で asyncio 割り込み可能

### 応用例

```python
# LCU ポーリング
async def lcu_ready_check_loop(lcu_client, config):
    async def check_ready():
        response = await lcu_client.get('/lol-matchmaking/v1/ready-check')
        if response['state'] == 'InProgress':
            await lcu_client.post('/lol-matchmaking/v1/ready-check/accept')
    
    await polling_loop(config, check_ready)

# AI 解説周期
async def ai_commentary_loop(groq_client, config):
    async def generate():
        result = await groq_client.create(
            model=config['model'],
            messages=[...]
        )
        # 表示...
    
    await polling_loop(config, generate)
```

### 参考実装

- **LCU:** lib/LoL_champ_select.py:138-172
- **AI:** lib/LoL_AI_Comment.py:216-240

---

## スナップショット確定

### 目的

イベント発生時刻の API データを固定化。後続の API 更新に影響されない参照を提供。

### パターン

```python
# イベント発生時
def capture_snapshot(lolapi):
    return {
        'timestamp': datetime.now(),
        'player_name': lolapi.player_name,
        'player_team': lolapi.player_team,
        'champion': lolapi.player_champion,
        'position': lolapi.player_position,
        'api_data': copy.deepcopy(lolapi.api_data),  # 深コピー重要
    }

async def on_game_end(lolapi):
    # 状態遷移時に snapshot を確定
    snapshot = capture_snapshot(lolapi)
    
    # 後は snapshot を参照
    # → API がリセットされても影響なし
    
    # 非同期処理（遅延あり）
    await asyncio.sleep(5)
    
    # snapshot の data を参照
    write_to_file(snapshot['api_data'])
    rename_recording(snapshot['champion'])
```

### 重要: 深コピーが必須

```python
# NG: 参照を保持（後で上書きされる）
snapshot = {
    'api_data': lolapi.api_data  # 参照のみ
}
# ... 後で lolapi.api_data が更新 → snapshot も変わる

# OK: 深コピー
import copy
snapshot = {
    'api_data': copy.deepcopy(lolapi.api_data)  # 値のコピー
}
# ... lolapi.api_data が更新 → snapshot は変わらない
```

### 参考実装

- **JSON 出力:** LoL_json.py:onEnd (api_data vs api_data_prev)
- **テスト:** tests/test_migration.py

---

## フォールバック戦略

### 目的

データ取得失敗時に段階的に代替値を使用。エラーを隠さず、ログと UI で可視化。

### パターン

```python
def get_value_with_fallback(primary, fallback, default):
    """
    primary (Callable) → fallback (Callable) → default
    各段階でログ出力
    """
    # Level 1: 優先値
    try:
        value = primary()
        if value:
            return value
    except Exception as e:
        logging.warning(f"Primary failed: {e}")
    
    # Level 2: 代替値
    try:
        value = fallback()
        if value:
            logging.warning(f"Using fallback")
            return value
    except Exception as e:
        logging.warning(f"Fallback failed: {e}")
    
    # Level 3: デフォルト
    logging.error(f"All sources exhausted, using default: {default}")
    return default
```

### 具体例: ロール推定

```python
def get_player_position(lolapi):
    """
    Level 1: assignedPosition（API から直取得）
    Level 2: inferredPosition（過去ゲームから推定）
    Level 3: "TOP"（硬いデフォルト）
    """
    # Level 1
    pos = lolapi.player_position
    if pos and pos != "NONE":
        return pos
    
    # Level 2: 前回ゲーム情報から推定
    if hasattr(lolapi, 'previous_position'):
        logging.warning(f"Position empty, using previous: {lolapi.previous_position}")
        return lolapi.previous_position
    
    # Level 3
    logging.error("Position unavailable, using default: TOP")
    return "TOP"
```

### 対面検出のフォールバック

```python
def get_opponent_champion(lolapi):
    position = get_player_position(lolapi)  # 既にフォールバック済み
    all_players = lolapi.GetAllPlayers() or []
    
    # Level 1: 同じレーンの敵を検索
    opponents = [
        p for p in all_players
        if p.get('position') == position and p['team'] != lolapi.player_team
    ]
    
    if opponents:
        logging.info(f"Opponent found: {opponents[0]['championName']}")
        return opponents[0]['championName']
    
    # Level 2: すべての敵から最初の1人（レーン不定）
    all_enemies = [p for p in all_players if p['team'] != lolapi.player_team]
    if all_enemies:
        logging.warning(f"Position mismatch, opponent: {all_enemies[0]['championName']}")
        return all_enemies[0]['championName']
    
    # Level 3: デフォルト
    logging.error("No opponent data available")
    return "Unknown"
```

### ログ戦略

```python
# ✓ 推奨: 各段階で理由を記録
logging.warning("Position empty, using fallback TOP")
logging.warning("Opponent not found, using Unknown")

# ✗ 推奨しない: エラーを隠す
try:
    pos = api.get_position()
except:
    pos = "TOP"  # 理由が不明
```

### 参考実装

- **ロール:** LoL_json.py:35-45
- **対面:** LoL_record.py:48-62, LoL_clip.py:74-82
- **AI:** lib/LoL_AI_Comment.py:179-200

---

## WebSocket再接続

### 目的

ネットワーク不安定環境で LCU/OBS 接続を保持。段階的な再接続戦略。

### パターン

```python
class WebSocketClient:
    def __init__(self, host, port, password, lockfile_path=None):
        self.config = {
            'host': host,
            'port': port,
            'password': password,
            'lockfile_path': lockfile_path,
        }
        self.ws = None
        self.last_reconnect = 0
    
    async def connect(self):
        """段階的な接続試行"""
        # Attempt 1: lockfile 読込
        if self.config['lockfile_path']:
            try:
                creds = read_lockfile(self.config['lockfile_path'])
                return self._create_connection(**creds)
            except FileNotFoundError:
                logging.debug("Lockfile not found, trying process lookup")
        
        # Attempt 2: プロセスから接続情報をパース
        try:
            creds = extract_from_process()
            return self._create_connection(**creds)
        except (OSError, ValueError) as e:
            logging.error(f"Connection failed: {e}")
            self.ws = None
            return False
    
    def _create_connection(self, host, port, password):
        """実接続"""
        try:
            self.ws = ReqClient(host=host, port=port, password=password)
            logging.info("Connected")
            return True
        except Exception as e:
            logging.error(f"Connection error: {e}")
            self.ws = None
            return False
    
    async def request(self, method, path):
        """リクエスト（再接続付き）"""
        if self.ws is None:
            # 再接続試行
            if await self.connect():
                logging.info("Reconnected")
            else:
                raise RuntimeError("Not connected")
        
        try:
            return self.ws.base_client.req(method, path)
        except Exception as e:
            logging.error(f"Request failed: {e}")
            self.ws = None  # 次回再接続を試みる
            raise
```

### 重要: 指数バックオフなし

```python
# 現在の実装: 次の polling cycle で単純に再試行
# (バックオフなし)

async def polling_loop(client):
    while True:
        try:
            result = await client.request(...)
        except ConnectionError:
            logging.warning("Disconnected, will reconnect next cycle")
            # 次のサイクルで自動的に client.connect() 呼び出し
        
        await asyncio.sleep(POLL_INTERVAL)  # e.g. 1 second
```

### トレードオフ

| 方式 | 利点 | 欠点 |
|------|------|------|
| 即座再試行 | 高可用性 | サーバー負荷増加、リトライストーム |
| 次周期再試行 | シンプル、安定 | 復帰に最大 POLL_INTERVAL 要する |
| 指数バックオフ | 負荷制御 | 実装複雑化 |

**推奨:** 次周期再試行（現在の実装）。必要に応じて exponential backoff への段階的移行。

### 参考実装

- **LCU:** lib/LoL_champ_select.py:89-112, 196-220
- **チャットポーラー:** lib/LoL_match_chat.py

---

## 実装チェックリスト

新規モジュール追加時の確認事項：

- [ ] イベント（onStart, onLoop, onEnd 等）が状態遷移と整合しているか
- [ ] 長時間 I/O は `asyncio.create_task()` で非ブロッキング化
- [ ] ネットワーク I/O は `asyncio.to_thread()` で asyncio loop をブロックしない
- [ ] 外部リソース（ファイル、OBS、API）のエラーをキャッチ + ログ出力
- [ ] リソースのクリーンアップが onClose で実装されているか
- [ ] 設定値の正当性（型、範囲）をチェック
- [ ] ドキュメントに API 仕様・制約を記載

