# LoLStreamingTool project knowledge

このフォルダーには、現在の LoLStreamingTool のコード・テスト・README で確認できるプロジェクト固有の挙動と運用上の注意をまとめます。

## 参照先

| Topic | 内容 |
| --- | --- |
| [runtime-lifecycle.md](runtime-lifecycle.md) | モジュール登録、イベント順序、試合終了・停止処理 |
| [data-contracts.md](data-contracts.md) | Live Client Data のラッパー、プレイヤー識別、イベント・価格計算 |
| [lcu-automation.md](lcu-automation.md) | Champ Select の自動化と確認付きチャット |
| [obs-workflows.md](obs-workflows.md) | OBS 録画、リプレイ、シーン切替 |
| [configuration-and-release.md](configuration-and-release.md) | 設定、ローカル資材、デバッグ出力、PyInstaller |

## Knowledge の境界

- このフォルダーは**本プロジェクトの実装・運用に固有**の情報を扱います。
- Riot API、LCU、OBS に共通する知識は [knowledge-base/](../knowledge-base/README.md) を参照します。プロジェクトの実装上の選択を API の保証として記述しません。
- 既知の実装挙動はソースやテストを Evidence として示します。推測や未検証事項は事実と分けて記載します。
- 変更時は Context、Observation、Evidence、Impact、Recommendation、Confidence を使い、コード変更と密接に関係する記述だけ更新します。
- ユーザー向け設定・操作手順の正本は [README.md](../README.md) です。

以前の `KNOWHOW.md`、`KNOWLEDGE_BASE.md`、`PATTERNS.md`、`KNOWLEDGE_EXTRACTION.md`、`EXAMPLES_AND_RECIPES.md`、`改善点.md` を整理し、現行コードで確認できる知識を移行しました。古い分析のうち確認できない指摘や、検証されていないサンプルコードは現在の事実として引き継いでいません。
