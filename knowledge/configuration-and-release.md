# Configuration and release

## Context

本アプリは Tkinter の設定画面から `env/settings.csv` を読み、選択した `lib/` モジュールに設定を渡します。PyInstaller では onedir 形式で配布します。

## Observation

- モジュールの `onSetup()` が `(category, variable, default)` を返し、設定 UI はカテゴリごとに表示します。一方、編集 UI と実行時の設定辞書は `variable` 名だけをキーにします。同じ変数名を複数カテゴリで使うと、値が衝突します。
- 起動時に `lib/*.py` をすべて import してから、有効モジュールのイベント関数を選びます。無効な機能も import 時点で依存パッケージが必要になる場合があります。
- `debug` ファイルがあると、実行時設定辞書が標準出力に出ます。この辞書には OBS パスワード等が含まれ得ます。
- PyInstaller spec は `env/chart.csv`、`env/item_list.csv`、`obs/`、AI プロンプト、および `lib/*.py` を収集します。設定・鍵は含めず、README は生成された onedir の `_internal/env/` と `_internal/key/` に別途配置するよう案内しています。
- PyInstaller 実行時の資材解決は `_MEIPASS` を基準にし、ログは実行ファイルの隣の `log/` に出力します。

## Evidence

- [LoLStreamingToolv2.py](../LoLStreamingToolv2.py): `onSetup`、設定 UI、設定辞書、debug 出力、`get_base_path`、logger
- [LoLStreamingToolv2.spec](../LoLStreamingToolv2.spec): パッケージに含める資材
- [README.md](../README.md): 開発起動、設定・鍵の配置、PyInstaller の手順

## Impact

- 同名変数を別カテゴリに追加しても、設定の保存・実行時に独立した値を維持できません。
- 無効化は機能の実行を止めますが、起動時の import やその依存関係までは分離しません。
- debug 出力を共有すると認証情報が漏れる可能性があります。ビルド成果物にはユーザー設定や鍵が自動では含まれません。

## Recommendation

- 新しい設定変数はプロジェクト内で一意にします。同名設定を独立させる設計変更では、UI widget、CSV 保存、実行時の設定辞書をまとめて見直します。
- 設定・鍵・OBS のローカル画像を成果物や Git に不用意に含めず、debug 出力は共有前に認証情報を除去します。
- ビルド資材や起動手順の詳細は [README.md](../README.md) を正本とし、このページでは実装上の制約だけを保ちます。

## Confidence

High（ソース、spec、README に基づく）。
