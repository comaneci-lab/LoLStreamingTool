# Runtime lifecycle

## Context

GUI が `lib/*.py` の機能をロードし、LoL の試合状態に応じて各モジュールのイベントハンドラーを呼び出します。

## Observation

- 起動時に `lib/*.py` をすべて import し、モジュール内のクラスを引数なしで生成します。選択されたモジュールはイベント関数の実行時に絞り込まれるため、未選択機能でも import 時の依存関係が必要です。
- `initialize`、`onApiUpdate`、`onStart`、`onLoop`、`onEndDetected`、`onEnd`、`onStopRequested`、`onClose` などは名前で登録されます。イベント呼び出しはハンドラーごとに順番に await され、通常のゲームループでは API 取得に `asyncio.to_thread` を使います。個別ハンドラーの例外はログ出力され、後続ハンドラーの呼び出しは継続します。
- API 取得が成功して試合状態が inactive なら、GameStart イベントの有無によらず `onStart` が呼ばれます。終了は GameEnd イベント、または API 取得失敗が連続 3 回に達した場合に処理されます。
- `onEndDetected` は終了を検知した時点の通知、`onEnd` は終了後の処理です。`onEnd` は API・試合状態・プレイヤー状態の deep copy を受け取り、別タスクとして開始されます。
- 終了タスクは新しい試合の検知時または監視停止時にキャンセルされる場合があります。したがって `onEnd` の完了は常に保証されません。通常のゲーム終了時に状態をリセットしてから、新しい試合の検知を行います。
- 前回スナップショットに GameEnd があり、次の API 応答で gameTime が小さくなった場合も新しい試合として検知します。

## Evidence

- [LoLStreamingToolv2.py](../LoLStreamingToolv2.py): モジュール登録、`trigger_event`、`lolrecord_main`、`start_end_handlers`、`is_new_game_snapshot`
- [LiveClientDataAPI.py](../LiveClientDataAPI.py): API 取得結果と前回データの保持
- [tests/test_migration.py](../tests/test_migration.py): GameStart/GameEnd の重複通知防止、シーン遅延処理のキャンセル
- [README.md](../README.md): 録画猶予、手動停止、新しい試合開始時の動作

## Impact

- 一時的な接続障害が 3 回連続すると、実際の試合終了と同様の処理が始まります。
- `onEnd` は deep copy を受け取りますが、非同期タスクが新試合または停止時にキャンセルされるため、終了処理の完了を前提にできません。
- `onEndDetected` と `onEnd` は別の段階です。録画停止のように終了時刻が重要な処理と、終了後の整理・出力を混同すると、設定した猶予やキャンセル方針に反します。

## Recommendation

- 終了時処理は「終了検知」「遅延中」「新試合」「手動停止」「アプリ終了」の各境界で、完了・即時実行・キャンセルのどれを行うか明記します。
- キャンセルされると困る副作用は `onEnd` タスクに任せきりにせず、所有タスクを管理し、境界で await するか明示的に完了させます。
- API 失敗回数をゲーム終了とみなすことは本アプリのポリシーであり、Live Client Data API の終了通知仕様ではありません。

## Confidence

High（アプリの現行ソースとテストで確認。3 回失敗が実際の試合終了を意味するかは API の保証ではありません）。
