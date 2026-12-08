# LCU automation

## Context

`LoL_champ_select` は LCU をポーリングし、Ready Check の自動承諾と Champ Select のホバーを行います。`LoL_match_chat` は試合成立後、確認されたチャット文だけを送ります。

## Observation

### Champion select

- 接続情報は設定済み lockfile を優先し、存在しなければ Windows の LeagueClientUx プロセス引数から取得します。LCU 要求は Basic Auth を使い、TLS 検証を無効にし、5 秒でタイムアウトします。
- ポーリング間隔は設定値を使い、最小 0.5 秒です。同期 HTTP 処理は `asyncio.to_thread` で実行されます。接続・要求に失敗した場合は状態をリセットし、次の周期で再接続を試みます。
- Ready Check は `state == "InProgress"`、`playerResponse == "None"`、かつ承諾前の場合に承諾要求を送ります。
- Champ Select の自分のロールは `localPlayerCellId` に対応する `myTeam[].assignedPosition` から得ます。未設定または未知のロールなら、ピック・バンを行いません。
- 自分の番のピックでは `pickable-champion-ids` を使い、応答が空または失敗した場合は BAN 済み・ピック済みを除いたチャンピオン一覧に fallback します。自分の番より前のピックホバーとバンでは、最初から同じ全一覧を候補元にします。バン候補は味方の選択中・ホバー中のチャンピオンも除外します。
- PATCH は `championId` のみを送り、選択を確定しません。既に同じ候補をホバーしている場合は重複要求を避けます。

### Match chat

- LCU の GameFlow phase が ChampSelect に入ると、設定メッセージを順番に確認します。チャット会話が作成されるまで最大 10 回、0.5 秒間隔で再確認します。
- 既定の確認タイムアウトは 15 秒です。承認されない場合や監視停止時は送信しません。Tk の確認画面・タイマーは Tk 所有スレッドで扱います。

## Evidence

- [lib/LoL_champ_select.py](../lib/LoL_champ_select.py): 接続、再試行、Ready Check、候補選択、ホバー
- [lib/LoL_match_chat.py](../lib/LoL_match_chat.py): phase 監視、確認 UI、停止処理
- [tests/test_champ_select.py](../tests/test_champ_select.py): 1 回だけの承諾、候補 fallback、未割当ロール、ホバーのみの確認
- [README.md](../README.md): ユーザー向け設定と Champ Select の動作
- [knowledge-base/knowledge/assigned-position.md](../knowledge-base/knowledge/assigned-position.md): `assignedPosition` の汎用的な扱い

## Impact

- Champion availability API の fallback はこのアプリの候補選択ポリシーです。全チャンピオンから候補を作ることが、個々の試合で選択可能である保証にはなりません。
- Riot クライアントの API 状態が遅れている場合、ロールが未確定の間は自動化が何もしないことがあります。TOP などの共通 default は使いません。
- これらはアプリのリトライ・UI 方針であり、LCU endpoint の保証として一般化しません。

## Recommendation

- Champ Select の自動化を変更するときは、未割当ロール、availability 応答の空・失敗、候補全件不可、自分の番前、停止中のケースをテストします。
- 自動化はホバーまでに留め、確定操作を加える場合は別途明示的な設定・確認を設けます。
- LCU endpoint や `assignedPosition` の一般仕様は [knowledge-base/](../knowledge-base/README.md) を確認し、ここには本アプリの consumer policy を記載します。

## Confidence

High（consumer code とユニットテストで確認。LCU endpoint の一般的な可用性は別途 API Knowledge を参照）。
