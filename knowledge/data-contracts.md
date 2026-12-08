# Project data contracts

## Context

このアプリは Live Client Data API の応答を `LiveClientDataAPI` で読み、プレイヤー・イベント・表示用データへ変換します。

## Observation

- `GetApiData()` は設定済み URL に GET し、TLS 検証を無効にして 5 秒でタイムアウトします。HTTP 200 以外と `RequestException` はどちらも `None` になります。
- `GetPlyerByName()` は `riotId` で検索します。`GetPlyerBriotIdGameName()` は `riotIdGameName` と `summonerName` のどちらでも検索します。呼び出し側は、どの名前形式を持っているかに応じて使い分けます。
- `LoadGameInfo()` は `activePlayer.riotId` から自分のプレイヤーを検索します。`activePlayer` に Riot ID がない辞書の場合に限り、`ORDER` / `TOP` を仮置きします。プレイヤーの `position` が空でもこの層では再取得せず、その値を保持します。
- `CheckNewEvent()` はイベントの `EventID` が前回より大きい場合だけ新規イベントとして扱います。ID のないイベントはログに出してスキップします。新しい試合のスナップショットを検出したとき、呼び出し側は EventID を初期化します。
- 表示データの `build_player_data()` は空のポジションにチーム内の並び順を使った仮のポジションを割り当てます。チームゴールドはアイテムの `total_gold × count` の合計で、実際に獲得したゴールドではありません。
- Champ Select のロール未確定時は別の扱いです。自動化は `assignedPosition` が認識できなければ何も実行しません（詳細は [lcu-automation.md](lcu-automation.md)）。

## Evidence

- [LiveClientDataAPI.py](../LiveClientDataAPI.py): `GetApiData`、`LoadGameInfo`、プレイヤー検索、`CheckNewEvent`
- [LoLStreamingToolv2.py](../LoLStreamingToolv2.py): `build_player_data`、アイテム価格合計、GameEnd 後の EventID 再初期化
- [knowledge-base/knowledge/assigned-position.md](../knowledge-base/knowledge/assigned-position.md): API の位置フィールドと、API 事実・消費側ポリシーの区別
- [knowledge-base/knowledge/item-gold-valuation.md](../knowledge-base/knowledge/item-gold-valuation.md): アイテム価値推定に関する汎用知識

## Impact

- `None` だけでは HTTP エラー、接続失敗、タイムアウトを区別できません。メインループはこの値を連続失敗の回数として扱います。
- `TOP` や並び順によるポジションはアプリ側の暫定値です。API がそのロールを割り当てた証拠として使うと、対面判定や表示を誤る可能性があります。
- EventID が欠落したイベントは現行処理で再試行・重複排除されず、スキップされます。

## Recommendation

- API のフィールド仕様と本アプリの代替値を明確に分け、ロール依存機能では未確定値を保持して延期・スキップできるようにします。
- 接続状態を改善する変更では、`None` 以外の失敗情報が必要かを呼び出し側と合わせて設計します。
- EventID のないイベントを処理する場合は、イベント内容に基づく代替キーを別途検証し、既存イベントとの重複をテストします。
- 表示ラベルではアイテム価格合計を「実ゴールド」と誤認させないようにします。

## Confidence

High（ここに記載した挙動は現行ソースで確認）。API が位置を確定する時刻などの外部仕様は、このコードだけでは保証しません。
