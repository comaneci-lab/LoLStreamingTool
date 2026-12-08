# 実装例 — Knowledge Base の活用

このファイルは、KNOWLEDGE_BASE.md と PATTERNS.md の知識を実際の実装にどう活用するかの例示です。

---

## 例題 1: 新規機能「ゲーム開始時の自動メッセージ送信」

### 要件

ゲーム開始時に Twitch チャットに自動でメッセージを送信する新規機能。

### 設計プロセス

#### ステップ 1: イベント駆動パターンを確認

**参考:** KNOWLEDGE_BASE.md → イベント駆動 → onStart ハンドラ

```python
async def onStart(self, obsadpt, lolapi, current_game_state, current_player_data):
    # ゲーム開始時に1度だけ実行
    pass
```

#### ステップ 2: 外部 API 呼び出しの安全性を確認

**参考:** PATTERNS.md → 非同期タスク管理

```python
# ✓ 推奨: 長時間 I/O は非ブロッキング
task = asyncio.create_task(self._send_twitch_message(...))
task.add_done_callback(self._report_error)

# ✗ 推奨しない: sync 呼び出しで loop をブロック
self._send_twitch_message_sync(...)  # NG!
```

#### ステップ 3: 設定名の衝突を避ける

**参考:** KNOWLEDGE_BASE.md → obs-config-name-collisions

```python
# ✗ NG: 他モジュールと同じ名前
('twitch_send', 'file_dir', '/path/to/logs')  # file_dir が衝突!

# ✓ OK: モジュール固有の名前
('twitch_send', 'twitch_send_enabled', 'true')
('twitch_send', 'twitch_send_message', 'Game started!')
('twitch_send', 'twitch_api_key', '...')
```

#### ステップ 4: エラーハンドリング

**参考:** PATTERNS.md → フォールバック戦略

```python
async def onStart(self, obsadpt, lolapi, current_game_state, current_player_data):
    try:
        # Twitch API に接続
        message = f"Playing as {lolapi.player_champion} {lolapi.player_position}"
        await self._send_message(message)
        logging.info("Twitch message sent")
    
    except asyncio.TimeoutError:
        logging.warning("Twitch API timeout, skipping message")
    except Exception as e:
        logging.error(f"Twitch send failed: {e}")
        # 失敗してもゲーム側は継続
```

#### ステップ 5: リソース cleanup

**参考:** PATTERNS.md → 非同期タスク管理 → on_close

```python
async def onClose(self, obsadpt, lolapi, current_game_state, current_player_data):
    # 送信待ち中のタスクをキャンセル
    if hasattr(self, 'send_task') and self.send_task:
        self.send_task.cancel()
        try:
            await self.send_task
        except asyncio.CancelledError:
            logging.info("Twitch send cancelled")
```

### 完成した実装の骨組み

```python
# lib/twitch_send.py

import asyncio
import logging

class TwitchSendManager:
    def __init__(self):
        self.send_task = None
    
    async def onSetup(self):
        return {
            ('twitch_send', 'twitch_send_enabled', 'true'),
            ('twitch_send', 'twitch_send_message', 'Game started!'),
            ('twitch_send', 'twitch_api_key', ''),
        }
    
    async def initialize(self, obsadpt, settings):
        self.enabled = settings.get('twitch_send_enabled') == 'true'
        self.message_template = settings.get('twitch_send_message', '')
        self.api_key = settings.get('twitch_api_key', '')
        
        if not self.api_key:
            logging.warning("Twitch API key not set")
            self.enabled = False
    
    async def onStart(self, obsadpt, lolapi, current_game_state, current_player_data):
        if not self.enabled:
            return
        
        # メッセージを構築
        message = self.message_template.format(
            champion=lolapi.player_champion,
            position=lolapi.player_position or "Unknown",
            enemy=self._get_opponent(lolapi),
        )
        
        # 非同期タスクで送信
        self.send_task = asyncio.create_task(
            self._send_message_async(message)
        )
        self.send_task.add_done_callback(self._on_send_done)
    
    async def _send_message_async(self, message):
        """Twitch API に非ブロッキングで送信"""
        try:
            # asyncio.to_thread() で blocking I/O をオフロード
            result = await asyncio.to_thread(
                self._send_message_sync, message
            )
            logging.info(f"Twitch sent: {message}")
        except asyncio.TimeoutError:
            logging.warning("Twitch API timeout")
        except Exception as e:
            logging.error(f"Twitch send error: {e}")
    
    def _send_message_sync(self, message):
        """Twitch API への同期呼び出し（別スレッドで実行）"""
        import requests
        response = requests.post(
            'https://api.twitch.tv/...',
            headers={'Authorization': f'Bearer {self.api_key}'},
            json={'message': message},
            timeout=5
        )
        response.raise_for_status()
        return response.json()
    
    def _get_opponent(self, lolapi):
        """KNOWLEDGE_BASE の Playbook-2 参照"""
        position = lolapi.player_position or "TOP"
        all_players = lolapi.GetAllPlayers() or []
        
        opponents = [
            p for p in all_players
            if p.get('position') == position and p['team'] != lolapi.player_team
        ]
        
        return opponents[0]['championName'] if opponents else "Unknown"
    
    @staticmethod
    def _on_send_done(task):
        """完了通知コールバック"""
        if task.cancelled():
            logging.info("Twitch send cancelled")
        elif task.exception():
            # エラーは already logged
            pass
    
    async def onClose(self, obsadpt, lolapi, current_game_state, current_player_data):
        """終了時にタスク完了を待つ"""
        if self.send_task and not self.send_task.done():
            self.send_task.cancel()
            try:
                await self.send_task
            except asyncio.CancelledError:
                logging.info("Twitch send cleanup")
```

---

## 例題 2: バグ修正「バロン/ヘラルド のチーム誤認識」

### 問題

**参考:** KNOWLEDGE_BASE.md → obs-player-position-reuse-bug

LoLStreamingToolv2.py:1168-1180 で Baron/Herald kill イベント処理時に、前回ループの `team` 変数を再利用しているため、異なるチームのボスキルが誤ったチームに加算される。

### 診断コード

```python
# 現在の実装（LoLStreamingToolv2.py:1150-1180）
for event in events:
    if event['EventName'] == 'ChampionKill':
        team = event['team']  # ✓ ここで team 設定
        # ...
    elif event['EventName'] == 'TurretKilled':
        team = event['team']  # ✓ ここでも team 設定
        # ...
    elif event['EventName'] == 'BaronAscendedHerald':
        # ✗ team 設定がない! 前回の team を使用
        await notify_onKill(..., team=team)  # 間違ったチーム!
```

### 修正方法

```python
# 修正後
for event in events:
    team = None  # 毎回リセット
    
    if event['EventName'] == 'ChampionKill':
        team = event['team']  # ✓
        # ...
    elif event['EventName'] == 'TurretKilled':
        team = event['team']  # ✓
        # ...
    elif event['EventName'] == 'BaronAscendedHerald':
        # 派生イベント; 誰が獲得したかを event から抽出
        team = self._extract_baron_team(event)
        if team:
            await notify_onKill(..., team=team)
        else:
            logging.warning("Baron team unclear, skipping")
            continue

def _extract_baron_team(self, event):
    """イベント構造からチーム情報を抽出"""
    # e.g. event['Killers'] を見て team を決定
    # または event['RealTimestamp'] 時点のチーム統計から推定
    pass
```

### テスト追加

```python
# tests/test_baron_team.py

class TestBaronTeamAttribution(unittest.TestCase):
    def test_baron_kill_team_correct(self):
        """同じゲーム内で異なるチームの baron キルが正しく記録される"""
        
        # Scenario:
        # - EVENT 1: ORDER team が Baron Kill
        # - EVENT 2: CHAOS team が Herald Kill
        
        events = [
            {'EventName': 'BaronAscendedHerald', 'RealTimestamp': 1000, ...},
            # (team 情報を含む)
            {'EventName': 'BaronAscendedHerald', 'RealTimestamp': 2000, ...},
        ]
        
        teams = []
        for event in events:
            team = extract_baron_team(event)
            teams.append(team)
        
        self.assertEqual(teams[0], 'ORDER')
        self.assertEqual(teams[1], 'CHAOS')
```

---

## 例題 3: リファクタリング「マッチアップ名導出の共通化」

### 現状（3 箇所で重複実装）

**参考:** KNOWLEDGE_BASE.md → know-match-name-derivation-pattern

```python
# LoL_record.py:48-62
# LoL_clip.py:74-82
# LoL_json.py:47-62
```

各処理で微妙に異なる position 判定、opponent 検索、Unknown fallback を実装。

### リファクタリング計画

#### ステップ 1: 共通ユーティリティの抽出

```python
# lib/lol_matchup_utils.py

def get_matchup_name(lolapi):
    """
    自プレイヤーと対面チャンピオンの matchup 名を返す
    
    Returns:
        str: "ChampionA_vs_ChampionB" (小文字、スペース削除)
        or  "Unknown_vs_Unknown" (data 不足時)
    
    Side effects:
        - position が空の場合は "TOP" に仮置き (logging.warning)
        - opponent が見つからない場合は "Unknown" (logging.warning)
    """
    
    # Position 取得
    position = lolapi.player_position
    if not position or position == "NONE":
        logging.warning("Position empty, using TOP")
        position = "TOP"
    
    # 自チャンピオン
    my_champ = lolapi.player_champion
    if not my_champ:
        logging.error("My champion unknown")
        my_champ = "Unknown"
    
    # 対面チャンピオン取得
    all_players = lolapi.GetAllPlayers() or []
    opponents = [
        p for p in all_players
        if p.get('position') == position and p['team'] != lolapi.player_team
    ]
    
    if opponents:
        enemy_champ = opponents[0]['championName']
    else:
        logging.warning(f"No opponent found for position {position}")
        enemy_champ = "Unknown"
    
    # フォーマット
    return f"{my_champ}_vs_{enemy_champ}".lower()
```

#### ステップ 2: 既存コードを置き換え

```python
# LoL_record.py (修正前)
champ_data = lolapi.GetPlyerByName(self.player_name)
# ... 複雑な position 抽出ロジック
opponents = [...]
# ... Unknown fallback

# LoL_record.py (修正後)
from lib.lol_matchup_utils import get_matchup_name
matchup = get_matchup_name(lolapi)
```

#### ステップ 3: テスト追加

```python
# tests/test_matchup_utils.py

class TestMatchupName(unittest.TestCase):
    def test_normal_case(self):
        """通常ケース: 両チャンピオン判明"""
        lolapi = SimpleNamespace(
            player_position='TOP',
            player_champion='Fiora',
            player_team='ORDER',
            GetAllPlayers=lambda: [
                {'position': 'TOP', 'team': 'CHAOS', 'championName': 'Jax'},
            ]
        )
        result = get_matchup_name(lolapi)
        self.assertEqual(result, 'fiora_vs_jax')
    
    def test_position_empty(self):
        """position 空の場合: TOP に仮置き"""
        lolapi = SimpleNamespace(
            player_position='',
            player_champion='Annie',
            player_team='ORDER',
            GetAllPlayers=lambda: [
                {'position': 'TOP', 'team': 'CHAOS', 'championName': 'Malphite'},
            ]
        )
        result = get_matchup_name(lolapi)
        self.assertEqual(result, 'annie_vs_malphite')
    
    def test_opponent_not_found(self):
        """対面見つからない場合: Unknown"""
        lolapi = SimpleNamespace(
            player_position='MIDDLE',
            player_champion='Ahri',
            player_team='ORDER',
            GetAllPlayers=lambda: []  # 敵データなし
        )
        result = get_matchup_name(lolapi)
        self.assertEqual(result, 'ahri_vs_unknown')
```

---

## まとめ

KNOWLEDGE_BASE と PATTERNS を活用することで：

1. **新規機能追加時** — イベント駆動、非同期パターン、エラーハンドリングが直接参照可能
2. **バグ修正時** — 既知の制限事項・危険なパターンが明示されており、改善案が分かる
3. **リファクタリング時** — 重複コード、共通化機会が知識ベースに記録されている
4. **テスト設計時** — パターン説明に edge case が含まれているため、網羅的なテストが書ける

**重要:** 知識ベースは生きた資産。新しい知識を発見したら段階的に登録し、昇格させていく。

