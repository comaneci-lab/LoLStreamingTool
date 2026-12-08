# OBS workflows

## Context

OBS WebSocket v5 は録画、リプレイ再生、シーン切替に使われます。個々の機能は `lib/` のイベントハンドラーからアダプターを呼び出します。

## Observation

### Recording

- 録画開始前に状態を確認し、既に録画中なら新たに開始しません。停止時も状態を確認し、停止済みなら二重停止を避けます。
- `record_end_delay` は終了検知から録画停止までの猶予です。新しい試合の検知または手動停止時は、保留中の停止をキャンセルして前の録画を即時停止します。
- OBS が返す出力パスを使いますが、ファイル名変更は固定 5 秒待ってから行い、拡張子を `.mp4` として組み立てます。
- `StartRecord()` は内部で OBS 要求の例外をログに記録して戻るため、録画マネージャー側では開始失敗を判定できません。

### Replay and scene switch

- リプレイ保存はキル・デス・アシスト等の設定イベントで予約されます。試合終了時は保存完了を確認してから必要な再生を行います。再生失敗時は削除せず、停止処理で再生表示を隠します。
- ただし `ClipReplay()` も OBS 要求の例外を内部でログに記録して戻ります。再生エラーが呼び出し元へ伝わらず、`delete_replays` が有効だと再生できなかったファイルを削除する可能性があります。
- `clip_id_name` の先頭は動画用 OBS ソース、後続は再生中に表示するソースです。ソース ID はシーン単位でキャッシュし、作成・削除時に該当シーンのキャッシュを無効化します。
- シーン切替の開始・終了トリガーはそれぞれ `api` または `event` から選べます。終了遅延は単調時計で管理し、新しい試合または手動停止で保留中の切替をキャンセルします。
- `ClipReplay()` は Windows の `\\` を `/` に変換してから OBS の `local_file` に渡します。

## Evidence

- [OBSAdpterv5.py](../OBSAdpterv5.py): シーンアイテム ID、録画状態、出力パス、リプレイ、OBS 要求
- [lib/LoL_record.py](../lib/LoL_record.py): 録画猶予、次試合・停止時の即時完了、リネーム
- [lib/LoL_clip.py](../lib/LoL_clip.py): 保存・再生・終了時処理
- [lib/LoL_scene_switch.py](../lib/LoL_scene_switch.py): 独立した trigger、遅延切替、キャンセル
- [tests/test_clip_features.py](../tests/test_clip_features.py)、[tests/test_migration.py](../tests/test_migration.py): OBS source、再生・削除、遅延切替の検証
- [README.md](../README.md): 設定値、停止・次試合・再生時のユーザー向け説明
- [knowledge-base/playbooks/capture-and-clean-up-obs-replays.md](../knowledge-base/playbooks/capture-and-clean-up-obs-replays.md): OBS リプレイの汎用 Playbook

## Impact

- 固定待機後の `.mp4` リネームは、OBS の実ファイル形式や書き込み時間と一致しない場合があります。
- シーンアイテム ID キャッシュはアプリ外で OBS シーンを変更した場合の無効化を検知しません。キャッシュ未命中時の直接検索結果も一覧キャッシュへ追加されません。
- OBS 要求は同期呼び出しです。async handler 内の要求が遅い場合、イベントループ上の他処理に遅延が及ぶ可能性があります。
- `StartRecord()` と `ClipReplay()` はアダプター内で例外をログに記録しますが、呼び出し元へ成功・失敗を返しません。`LoL_clip` の再生失敗テストは呼び出し元へ例外が伝わるケースを確認しており、アダプター内部で握られた OBS エラーまでは検証していません。

## Recommendation

- 録画形式を変更するときは、リネーム後の拡張子とファイル実体を確認します。固定待機を変える場合は OBS 実機と失敗時の挙動を合わせて検証します。
- シーンを外部から編集した後や再接続後のキャッシュ整合性を保つ必要があるなら、シーン単位の無効化・再取得を明示します。
- 重要な OBS 操作は成功・失敗を呼び出し元で判別できるようにし、再試行や状態遷移を成功形の fallback にしません。
- リプレイを失いたくない場合は `delete_replays` を無効にします。削除を安全に有効化するには、OBS アダプターから再生失敗を呼び出し元へ伝える変更と、その経路を含むテストが必要です。

## Confidence

High（記載した挙動は consumer code / README / テストで確認）。OBS の実機ファイル書き込み時間や設定依存の挙動は環境で検証してください。
