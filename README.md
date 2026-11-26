# LoLStreamingTool

League of Legends の Live Client Data API を監視し、OBS の録画・表示を制御する Windows 向けツールです。対象は v2 のみです。処理の詳細と移行時の注意点は [分析・ノウハウ](KNOWHOW.md) を参照してください。

## ソースからの起動

1. Windows の Python と Tkinter を用意します。OBS Studio の WebSocket と LoL クライアントも必要です。
2. このフォルダーで仮想環境を作り、`python -m pip install -r requirements.txt` で依存パッケージをインストールします。
3. `env/settings.csv` の接続先、OBS パスワード、保存先、シーン・ソース名を環境に合わせます。移行時のローカル設定はコピー済みですが、Git には含めません。
4. `python LoLStreamingToolv2.py` で起動します。モジュールを選び「実行」を押します。

`obs/` の画像は既存環境からコピーしたローカル資材で、Git 管理外です。別環境には同じ構成で配置してください。AI 実況には `key/groq_api_key.txt`、スプレッドシート連携には `key/service_account.json` とシート ID を記載した `key/htc_spreadsheet_id.txt` が必要です。鍵と設定は共有・公開しないでください。

## PyInstaller

`LoLStreamingToolv2.spec` はプロジェクトフォルダーから使用します。別途 PyInstaller をインストールし、`pyinstaller LoLStreamingToolv2.spec` を実行します。設定・鍵はビルドに含めないため、生成された onedir の `_internal/env/settings.csv` と `_internal/key/` に手動で配置してください。ビルド時に `obs/` の画像が必要です。ビルドと実機動作は環境依存です。
