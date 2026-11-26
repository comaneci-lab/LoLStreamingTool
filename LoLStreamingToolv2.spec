from PyInstaller.utils.hooks import collect_submodules, collect_data_files
from pathlib import Path

# 必要なサブモジュールをまとめて収集
hidden = []
hidden += collect_submodules('oauth2client')
hidden += collect_submodules('googleapiclient')
hidden += collect_submodules('pandas')
hidden += collect_submodules('google_auth_oauthlib')
hidden += collect_submodules('google_auth_httplib2')
hidden += collect_submodules('gspread')
hidden += collect_submodules('openai')
hidden += collect_submodules('httpx')
hidden += collect_submodules('flask')
hidden += collect_submodules('flask_cors')
hidden += collect_submodules('obswebsocket')

# データファイル（pandas 等のバイナリを含める）
datas = collect_data_files('pandas')

# プロジェクト内のデータフォルダを追加
datas += [
    ('env/chart.csv', 'env'),
    ('env/item_list.csv', 'env'),
    ('obs', 'obs'),
    ('test/BASE_PROMPT.txt', 'test'),
    ('test/SYSTEM_PROMPT.txt', 'test'),
]
datas += [(str(path), 'lib') for path in Path('lib').glob('*.py')]

a = Analysis(
    ['LoLStreamingToolv2.py'],
    pathex=['.'],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    exclude_binaries=True,
    name='LoLStreamingToolv2',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='LoLStreamingToolv2',
)
