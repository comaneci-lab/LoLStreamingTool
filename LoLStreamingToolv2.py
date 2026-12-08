from OBSAdpterv5 import OBSAdpter
from LiveClientDataAPI import LiveClientDataAPI

import tkinter as tk
from tkinter import ttk
import asyncio
import threading


from dataclasses import dataclass
import datetime
import urllib3
import csv
import copy
import sys
import json

import tkinter as tk
import os
import sys
import csv
import json
from tkinter import messagebox
import threading

from collections import defaultdict

import importlib
import pathlib
import inspect

import logging

from pathlib import Path
import winsound

#api対応
from flask import Flask, jsonify
from flask_cors import CORS


# ...（LoLRecordの関数やクラス定義は省略）...

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

################ クラス定義 ################

class TextRedirector:
    def __init__(self, text_widget):
        self.text_widget = text_widget

    def write(self, s):
        self.text_widget.insert(tk.END, s)
        self.text_widget.see(tk.END)

    def flush(self):
        pass  # 何もしなくてOK

class App:
    def get_base_path(self):
        if getattr(sys, 'frozen', False):
            # PyInstaller 実行時（onefile/onedir）の一時展開ディレクトリを返す
            return pathlib.Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent))
        else:
            # スクリプト実行時
            return pathlib.Path(__file__).parent

    def filter_event_functions(self,event_functions, selected_modules):
        active_libs = [name for name, enabled in selected_modules.items() if enabled]
        filtered = {}
        for event, funcs in event_functions.items():
            filtered[event] = [
                func for func in funcs
                if func.__module__ in active_libs
            ]
        return filtered

    def start_script(self):

        # 標準出力をテキストエリアに出力
        sys.stdout = self.lolrecord_stdout

        # チェックボックス状態を保存
        self.save_checkbox_states()
        # 実行前にモジュール状態を保存
        self.save_module_states()

        if self.lolrecord_task is None or self.lolrecord_task.done():

            self.edited_settings = {
                variable: self.entry_widgets[variable].get()
                for _, variable, _ in self.current_settings
            }

            # 設定をJSON文字列に変換    
            settings_str = json.dumps(self.edited_settings)


            # 選択したチェックボックス
            selected_checkbox = {
                name: var.get()
                for name, var in self.checkbox_vars.items()
            }

            # 選択したモジュール
            selected_modules = {
                name: var.get()
                for name, var in self.module_vars.items()
            }

            # event_functionsを選択モジュールでフィルタ
            filtered_event_functions = self.filter_event_functions(self.event_functions, selected_modules)

            # 汎用ランナーでプログラムを起動（例えば lolrecord_main など）
            self.start_program(lolrecord_main, settings_str, filtered_event_functions)
    
    def stop_script(self):
        if self.lolrecord_task is not None:
            self.running = False
            print("スクリプト停止")

    def save_settings(self):
        base_path = self.get_base_path()
        settings_file = base_path / 'env' / 'settings.csv'
        settings_file.parent.mkdir(parents=True, exist_ok=True)  # env フォルダ作成
        
        with open(settings_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['category', 'variable', 'value'])
            for category, variable, value in self.edited_settings:
                writer.writerow([category, variable, value])

    def on_closing(self):

        # ウィンドウ閉じる前にモジュール状態を保存
        try:
            self.save_module_states()
        except Exception:
            play_error_sound()  # エラー音を鳴らす
            pass

        # チェックボックス状態を保存
        try:
            self.save_checkbox_states()
        except Exception:
            play_error_sound()  # エラー音を鳴らす
            pass

        # 編集後の設定を [(category, variable, value)] の形で取得
        self.edited_settings = []

        for category, items in self.grouped.items():
            for var_name, default_value  in items:
                try:
                    value = self.entry_widgets[var_name].get()
                except KeyError:
                    value = default_value
                self.edited_settings.append((category, var_name, value))

        # 比較用に current_settings をソートしておくと確実
        if sorted(self.edited_settings) != sorted(self.current_settings):
            result = messagebox.askokcancel("設定変更の確認", "設定内容が変更されています。\n保存しますか？")
            if result:
                self.save_settings()
                print("設定を保存しました。")
            else:
                print("設定は保存されませんでした。")
        self.running = False
        for close_ui in self.ui_close_handlers:
            close_ui()
        if self.lolrecord_task is not None and not self.lolrecord_task.done():
            try:
                self.lolrecord_task.result(timeout=10)
            except asyncio.TimeoutError:
                self.lolrecord_task.cancel()
                print("監視処理の終了を10秒で打ち切りました。", flush=True)
            except Exception as ex:
                print(f"監視処理の終了確認中にエラーが発生しました: {ex}", flush=True)
        root.destroy()

    def load_settings(self, base_path=None):
        if base_path is None:
            base_path = get_base_path()
        settings = []
        settings_file = base_path / 'env' / 'settings.csv'
        with open(settings_file, newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                category = row.get('category', '').strip()
                variable = row.get('variable', '').strip()
                value = row.get('value', '').strip()
                if category and variable:
                    settings.append((category, variable, value))
        return settings

    def get_available_modules(self, lib_dir=None):
        if lib_dir is None:
            lib_dir = self.get_base_path() / "lib"
        else:
            lib_dir = Path(lib_dir)
        
        if not lib_dir.exists():
            print(f"[ERROR] libディレクトリが存在しません: {lib_dir}", flush=True)
            return []

        return [f.stem for f in lib_dir.glob("*.py") if f.name != "__init__.py"]

    def load_module_states(self):
        """前回のモジュール選択をenv/module_states.jsonから読み込む"""
        try:
            path = self.get_base_path() / "env" / "module_states.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            play_error_sound()  # エラー音を鳴らす
            logging.error("モジュール状態の読み込み失敗", exc_info=True)
            print(f"モジュール状態の読み込み失敗: {e}", flush=True)
        return {}

    def save_module_states(self):
        """現在のモジュール選択をenv/module_states.jsonへ保存する"""
        try:
            path = self.get_base_path() / "env" / "module_states.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            states = {name: bool(var.get()) for name, var in self.module_vars.items()}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(states, f, ensure_ascii=False, indent=2)
        except Exception as e:
            play_error_sound()  # エラー音を鳴らす
            logging.error("モジュール状態の保存失敗", exc_info=True)
            print(f"モジュール状態の保存失敗: {e}", flush=True)

    def cleanup_deleted_module_configs(self):
        """libフォルダから削除されたモジュールの設定を自動削除"""
        base_path = self.get_base_path()
        
        available_modules = set(self.get_available_modules(base_path / "lib"))
        available_modules.add("共通")  # 共通カテゴリは常に保持
        
        # module_states.json をクリーンアップ
        try:
            module_states_path = base_path / "env" / "module_states.json"
            if module_states_path.exists():
                with open(module_states_path, "r", encoding="utf-8") as f:
                    module_states = json.load(f)
                
                deleted_modules = set(module_states.keys()) - available_modules
                if deleted_modules:
                    cleaned_states = {k: v for k, v in module_states.items() if k in available_modules}
                    with open(module_states_path, "w", encoding="utf-8") as f:
                        json.dump(cleaned_states, f, ensure_ascii=False, indent=2)
                    print(f"[削除されたモジュール設定を削除] {', '.join(deleted_modules)}", flush=True)
                    logging.info(f"削除されたモジュール設定を削除: {', '.join(deleted_modules)}")
        except Exception as e:
            logging.error(f"module_states.jsonのクリーンアップ失敗: {e}", exc_info=True)
        
        # checkbox_states.json をクリーンアップ
        try:
            checkbox_states_path = base_path / "env" / "checkbox_states.json"
            if checkbox_states_path.exists():
                with open(checkbox_states_path, "r", encoding="utf-8") as f:
                    checkbox_states = json.load(f)
                
                deleted_modules = set(checkbox_states.keys()) - available_modules
                if deleted_modules:
                    cleaned_states = {k: v for k, v in checkbox_states.items() if k in available_modules}
                    with open(checkbox_states_path, "w", encoding="utf-8") as f:
                        json.dump(cleaned_states, f, ensure_ascii=False, indent=2)
                    print(f"[チェックボックス状態から削除] {', '.join(deleted_modules)}", flush=True)
                    logging.info(f"チェックボックス状態から削除: {', '.join(deleted_modules)}")
        except Exception as e:
            logging.error(f"checkbox_states.jsonのクリーンアップ失敗: {e}", exc_info=True)
        
        # settings.csv をクリーンアップ
        try:
            settings_path = base_path / "env" / "settings.csv"
            if settings_path.exists():
                settings = []
                with open(settings_path, "r", newline="", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        category = row.get("category", "").strip()
                        if category in available_modules:
                            settings.append(row)
                
                if len(settings) > 0:
                    # 元のデータと比較して削除された行があるか確認
                    original_count = sum(1 for _ in open(settings_path, "r", newline="", encoding="utf-8"))
                    if original_count - 1 != len(settings):  # -1 はヘッダー行
                        with open(settings_path, "w", newline="", encoding="utf-8") as f:
                            if settings:
                                writer = csv.DictWriter(f, fieldnames=["category", "variable", "value"])
                                writer.writeheader()
                                writer.writerows(settings)
                        
                        deleted_categories = available_modules ^ set(row.get("category") for row in settings)
                        if deleted_categories:
                            print(f"[削除されたモジュール設定をsettings.csvから削除] {', '.join(deleted_categories)}", flush=True)
                            logging.info(f"削除されたモジュール設定をsettings.csvから削除: {', '.join(deleted_categories)}")
        except Exception as e:
            logging.error(f"settings.csvのクリーンアップ失敗: {e}", exc_info=True)

    def load_checkbox_states(self):
        """env/checkbox_states.json から前回のカテゴリチェック状態を読み込む"""
        try:
            path = self.get_base_path() / "env" / "checkbox_states.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            play_error_sound()  # エラー音を鳴らす
            logging.error("チェックボックス状態の読み込み失敗", exc_info=True)
        return {}

    def save_checkbox_states(self):
        print("チェックボックス状態を保存中...")
        try:
            path = self.get_base_path() / "env" / "checkbox_states.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            states = {name: bool(var.get()) for name, var in self.checkbox_vars.items()}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(states, f, ensure_ascii=False, indent=2)
        except Exception as e:
            play_error_sound()  # エラー音を鳴らす
            logging.error("チェックボックス状態の保存失敗", exc_info=True)

    def __init__(self, root):
        # ウィンドウの初期幅・高さを指定（出力高さと同様に幅を固定したい場合）
        # 調整したい値を desired_width / desired_height に変更してください
        desired_width = 550   # ウィンドウ幅 (px)
        desired_height = 800   # ウィンドウ高さ (px)
        root.geometry(f"{desired_width}x{desired_height}")
        root.minsize(550, 600)  # 最小サイズを指定（任意）
        root.update_idletasks()

        # 以降の UI 構築で root を参照するため self.root は後で設定します
        

        base_path = self.get_base_path()
        self.current_settings = load_settings(base_path)  # 修正：base_path を渡す
        self.entry_widgets = {}
        self.checkbox_vars = {}

        # libフォルダから削除されたモジュールの設定をクリーンアップ
        self.cleanup_deleted_module_configs()

        lib_path = self.get_base_path() / "lib"
        sys.path.insert(0, str(lib_path))  # モジュール検索パスに追加



        # ライブラリ登録の初期化
        loaded_classes = {}
        self.ui_close_handlers = []
        self.event_functions = {
                "__init__": [],
                "onSetup": [],
                "initialize": [],
                "onApiUpdate": [],
                "onNewGameDetected": [],
                "onEndDetected": [],
                "onStopRequested": [],
                "onStart": [],
                "onLoop": [],
                "onKill": [],
                "onDeath": [],
                "onAssist": [],
                "onEnd": [],
                "onClose": [],
            }

        # ライブラリの読み込み＋インスタンス化
        for file in lib_path.glob("*.py"):
            if file.name == "__init__.py":
                continue

            module_name = file.stem

            try:
                module = importlib.import_module(module_name)

                # 関数を抽出（そのモジュール内限定）
                for name, func in inspect.getmembers(module, inspect.isfunction):
                    if inspect.getmodule(func) != module:
                        continue

                    if name in self.event_functions:
                        self.event_functions[name].append(func)

                # クラスを抽出してインスタンス化
                for name, cls in inspect.getmembers(module, inspect.isclass):
                    if name.startswith("_") or inspect.getmodule(cls) != module:
                        continue

                    # obsadpt を渡してインスタンス化（引数が必要な場合）
                    try:
                        instance = cls()
                        if hasattr(instance, "set_ui_root"):
                            instance.set_ui_root(root)
                            self.ui_close_handlers.append(instance.close_ui)
                        loaded_classes[name] = instance

                        # onLoop などのイベント関数があれば登録
                        for method_name in self.event_functions:
                            #イベント関数がなければスキップ
                            if not hasattr(instance, method_name):
                                continue

                            method = getattr(instance, method_name)
                            if inspect.iscoroutinefunction(method):
                                self.event_functions[method_name].append(method)

                    except Exception as e:
                        logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
                        print(f"{name} のインスタンス化失敗: {e}")

            except Exception as e:
                play_error_sound()  # エラー音を鳴らす
                logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
                print(f"{module_name} 読み込み失敗: {e}")


        self.grouped = defaultdict(list)
        for category, var, val in self.current_settings:
            self.grouped[category].append((var, val))

        ## ここにライブラリの設定値を作る処理を追加する
        #ライブラリから設定を読みだして、self.current_settingsに追加する
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

        # onSetup を呼ぶ（非同期化された onSetup に対応）
        try:
            for func in self.event_functions.get("onSetup", []):
                name = getattr(func, "__name__", str(func))
                try:
                    if inspect.iscoroutinefunction(func):
                        # 非同期関数はイベントループ上で実行し、結果を待つ
                        future = asyncio.run_coroutine_threadsafe(func(), self.loop)
                        result = future.result(timeout=10)  # 必要に応じてタイムアウトを調整
                    else:
                        # 同期関数はそのまま呼ぶ
                        result = func()

                    existing_keys = {(category, var) for category, var, _ in self.current_settings}
                    for category, var, val in result:
                        if (category, var) not in existing_keys:
                            self.current_settings.append((category, var, val))
                            existing_keys.add((category, var))
                            self.grouped[category].append((var, val))
 
                except Exception as ex:
                    logging.error(f"onSetup({name}) 実行エラー", exc_info=True)
                    print(f"[onSetup:{name}] エラー: {ex}", flush=True)
        except Exception as e:
            play_error_sound()  # エラー音を鳴らす
            logging.error("onSetup実行エラー", exc_info=True)
            print(f"onSetup 実行エラー: {e}", flush=True)

        
        # スクロール可能なフォーム領域を作成（Canvas + vertical scrollbar）
        container = tk.Frame(root)
        container.pack(fill="both", expand=False, padx=10, pady=10)

        self._form_canvas = tk.Canvas(container, borderwidth=0, highlightthickness=0)
        # 固定高さを指定（px）。例: 500px に制限して下の出力テキスト領域を圧迫しない
        desired_height = 500
        container.configure(height=desired_height)
        container.pack_propagate(False)   # container のサイズを子に従属させない（固定高さを有効にする）
        self._form_canvas.config(height=desired_height)

        # スクロールバーのスタイルを作成して視認性を向上
        style = ttk.Style()
        try:
            style.theme_use('clam')  # clam テーマはスクロールバーの色設定が反映されやすい
        except Exception:
            pass
        style.configure(
            'Custom.Vertical.TScrollbar',
            troughcolor='#2b2b2b',   # 溝の色
            background='#5a5a5a',    # スクロールハンドルの色
            arrowcolor='#ffffff',    # 矢印の色（テーマによっては無視される）
            bordercolor='#3a3a3a',
            lightcolor='#6f6f6f',
            darkcolor='#1f1f1f',
            width=14
        )

        # ttk Scrollbar を使いスタイルを適用
        vsb = ttk.Scrollbar(container, orient="vertical", command=self._form_canvas.yview, style='Custom.Vertical.TScrollbar')
        self._form_canvas.configure(yscrollcommand=vsb.set)

        vsb.pack(side="right", fill="y", padx=(2,0))
        self._form_canvas.pack(side="left", fill="both", expand=True)

        # 内部フレーム（ここに既存の form ウィジェットを追加する）
        scrollable_frame = tk.Frame(self._form_canvas)
        self._form_window = self._form_canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")

        # self.form_frame を既存コードが参照するようにしておく
        self.form_frame = scrollable_frame

        # canvas の scrollregion を更新
        def _on_frame_configure(event):
            self._form_canvas.configure(scrollregion=self._form_canvas.bbox("all"))

        scrollable_frame.bind("<Configure>", _on_frame_configure)

        # Canvas の幅変更時に内部ウィンドウの幅も合わせる
        def _on_canvas_configure(event):
            try:
                self._form_canvas.itemconfig(self._form_window, width=event.width)
            except Exception:
                pass

        self._form_canvas.bind("<Configure>", _on_canvas_configure)

        # マウスホイールでスクロール（Windows/macOS/Linux対応）
        def _on_mousewheel(event):
            if event.num == 4:
                self._form_canvas.yview_scroll(-1, "units")
            elif event.num == 5:
                self._form_canvas.yview_scroll(1, "units")
            else:
                # Windows / macOS
                self._form_canvas.yview_scroll(int(-1*(event.delta/120)), "units")

        # バインドは root 全体で受けると確実
        root.bind_all("<MouseWheel>", _on_mousewheel)
        root.bind_all("<Button-4>", _on_mousewheel)
        root.bind_all("<Button-5>", _on_mousewheel)
        

        row = 0
        self.checkbox_states = self.load_checkbox_states()

        for category, items in self.grouped.items():

            # チェックボックス（カテゴリ名）
            initial_chk = self.checkbox_states.get(category, category not in ("LoL_scene_switch", "LoL_champ_select"))
            # 既に同名の var が存在していればそれを更新、なければ新規作成
            if category in self.checkbox_vars:
                var = self.checkbox_vars[category]
                var.set(initial_chk)
            else:
                var = tk.BooleanVar(value=initial_chk)
                self.checkbox_vars[category] = var
            checkbox = tk.Checkbutton(self.form_frame, text=category, variable=var)
            checkbox.grid(row=row, column=0, sticky="w", padx=5, pady=5)

            # テキストエリア（縦並び）
            for i, (var_name, default) in enumerate(items):
                label = tk.Label(self.form_frame, text=var_name, anchor="w", width=20)
                label.grid(row=row + i, column=1, sticky="w", padx=2)
                entry = tk.Entry(self.form_frame, width=40)
                entry.insert(0, default)
                entry.grid(row=row + i, column=2, padx=2, pady=2, sticky="w")
                self.entry_widgets[var_name] = entry

            # 区切り線
            separator = tk.Frame(self.form_frame, height=1, bg="gray", bd=0)
            separator.grid(row=row + len(items), column=0, columnspan=3, sticky="ew", pady=(5, 10))

            row += len(items) + 1

        # ライブラリチェックボックス用のフレーム（横並び）
        self.module_frame = tk.Frame(self.form_frame)
        self.module_frame.grid(row=row, column=0, columnspan=3, sticky="w", pady=(10, 10))

        # 前回の選択状態を読み込んでチェックボックス初期値に使う
        self.module_states = self.load_module_states()
        self.module_vars = {}
        module_names = self.get_available_modules()
        for i, name in enumerate(module_names):
            if name in self.checkbox_vars:
                self.module_vars[name] = self.checkbox_vars[name]
                continue

            initial = self.module_states.get(name, True)  # 前回値があれば使用、なければ True
            var = tk.BooleanVar(value=initial)
            cb = tk.Checkbutton(self.module_frame, text=name, variable=var)
            cb.pack(side="left", padx=5)
            self.module_vars[name] = var

        row += 1  # 次の要素があれば、rowを進めておく

        # 1. 実行・停止ボタンを一番上に横並びで配置
        self.button_frame = tk.Frame(root)
        self.button_frame.pack(pady=(10, 0))  # 上に余白

        #　実行ボタン
        start_button = tk.Button(self.button_frame, text="実行", command=self.start_script, width=15, height=2)
        start_button.pack(side="left", padx=10)

        #　停止ボタン
        stop_button = tk.Button(self.button_frame, text="停止", command=self.stop_script, width=15, height=2)
        stop_button.pack(side="left", padx=10)


        # 2. ON/OFFチェックボックスをその下に横並びで配置
        self.option_frame = tk.Frame(root)
        self.option_frame.pack(pady=(10, 0))

        # テキストエリアを追加（固定高さをピクセルで指定するパターン）
        # - desired_output_height を調整して高さを変えてください（px）
        output_container = tk.Frame(root)
        output_container.pack(fill="x", padx=10, pady=10)
        desired_output_height = 200  # px 単位の高さ（調整可）
        output_container.configure(height=desired_output_height)
        output_container.pack_propagate(False)  # container の高さを維持
        self.output_text_area = tk.Text(output_container, bg="#222", fg="#eee")
        self.output_text_area.pack(fill="both", expand=True)

        self.root = root
        self.root.title("LoLRecord GUI")
        self.loop = asyncio.new_event_loop()
        self.lolrecord_task = None
        self.INQ_task = None
        self.running = False
        self.INQ_running = False

        self.lolrecord_stdout = TextRedirector(self.output_text_area)


        # 必要に応じて他のウィジェットも追加

        # ウィンドウの閉じるボタンが押されたときの処理
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

        # asyncioループを別スレッドで回す
        threading.Thread(target=self.loop.run_forever, daemon=True).start()


    def start_program(self, coro_func, *args):
        """汎用のプログラム起動メソッド。
        `coro_func` は非同期関数を想定。
        必要なら `is_running` コールバックを自動付与する。
        """
        if self.lolrecord_task is None or self.lolrecord_task.done():
            self.running = True
            self.lolrecord_task = asyncio.run_coroutine_threadsafe(
                self._program_wrapper(coro_func, *args), self.loop
            )

    async def _program_wrapper(self, coro_func, *args):
        try:
            sig = inspect.signature(coro_func)
            # 引数の個数が args + 1 の場合は is_running を追加して呼び出す
            if len(sig.parameters) == len(args) + 1:
                await coro_func(*args, lambda: self.running)
            else:
                await coro_func(*args)
        except Exception as e:
            play_error_sound()
            logging.error("プログラム実行中にエラーが発生しました", exc_info=True)
            print(f"プログラム実行中にエラーが発生しました: {e}", flush=True)


@dataclass
class Player_Data:
    def __init__(self):
        self.level   = 1
        self.AD      = 0
        self.AP      = 0
        self.kills   = 0
        self.deaths  = 0
        self.assists = 0
        self.q_level = 0
        self.w_level = 0
        self.e_level = 0
        self.r_level = 0
    
    def reset(self):
        self.level   = 1
        self.AD      = 0
        self.AP      = 0
        self.kills   = 0
        self.deaths  = 0
        self.assists = 0
        self.q_level = 0
        self.w_level = 0
        self.e_level = 0
        self.r_level = 0

    def updata(self, activePlayer,allPlayers):
        self.level   = activePlayer['level']
        self.AD      = activePlayer['championStats']['attackDamage']
        self.AP      = activePlayer['championStats']['abilityPower']
        self.q_level = activePlayer['abilities']['Q']['abilityLevel']
        self.w_level = activePlayer['abilities']['W']['abilityLevel']
        self.e_level = activePlayer['abilities']['E']['abilityLevel']
        self.r_level = activePlayer['abilities']['R']['abilityLevel']
        self.kills   = allPlayers["scores"]["kills"]
        self.deaths  = allPlayers["scores"]["deaths"]
        self.assists = allPlayers["scores"]["assists"]

class Game_State:
    def __init__(self):
        self.game_active    = False
        self.spectate_mode  = False
        self.team_stats = {
            "ORDER": {
                "ChampionKill": 0,
                "DragonKill": 0,
                "HordeKill": 0,
                "BaronKill": 0,
                "HeraldKill": 0,
                "AtakhanKill": 0,
                "TurretKilled":0,
                "feat_of_tower": False,
                "feat_of_kill": False,
                "feat_of_monster": False,
                "feat_of_strength":False,
                "Dragons":{
                    1:"",
                    2:"",
                    3:"",
                    4:""
                },
                "teamGold":0

            },
            "CHAOS": {
                "ChampionKill": 0,
                "DragonKill": 0,
                "HordeKill": 0,
                "BaronKill": 0,
                "HeraldKill": 0,
                "AtakhanKill": 0,
                "TurretKilled":0,
                "feat_of_tower": False,
                "feat_of_kill": False,
                "feat_of_monster": False,
                "feat_of_strength":False,
                "Dragons":{
                    1:"",
                    2:"",
                    3:"",
                    4:""
                },
                "teamGold":0
            }
        }
        self.structure = {}
    
    def reset(self):
        self.game_active    = False
        self.spectate_mode  = False
        self.team_stats = {
            "ORDER": {
                "ChampionKill": 0,
                "DragonKill": 0,
                "HordeKill": 0,
                "BaronKill": 0,
                "HeraldKill": 0,
                "AtakhanKill": 0,
                "TurretKilled":0,
                "feat_of_tower": False,
                "feat_of_kill": False,
                "feat_of_monster": False,
                "feat_of_strength":False,
                "Dragons":{
                    1:"",
                    2:"",
                    3:"",
                    4:""
                },
                "teamGold":0

            },
            "CHAOS": {
                "ChampionKill": 0,
                "DragonKill": 0,
                "HordeKill": 0,
                "BaronKill": 0,
                "HeraldKill": 0,
                "AtakhanKill": 0,
                "TurretKilled":0,
                "feat_of_tower": False,
                "feat_of_kill": False,
                "feat_of_monster": False,
                "feat_of_strength":False,
                "Dragons":{
                    1:"",
                    2:"",
                    3:"",
                    4:""
                },
                "teamGold":0
            }
        }
        self.structure = {}

    def to_dict(self):
        """実況用に必要な最小限の情報だけを返す"""
        return {
            "blue": {
                "gold": self.team_stats["ORDER"]["teamGold"],
                "kills": self.team_stats["ORDER"]["ChampionKill"],
                "towers": self.team_stats["ORDER"]["TurretKilled"],
                "dragons": self.team_stats["ORDER"]["DragonKill"],
                "barons": self.team_stats["ORDER"]["BaronKill"],
            },
            "red": {
                "gold": self.team_stats["CHAOS"]["teamGold"],
                "kills": self.team_stats["CHAOS"]["ChampionKill"],
                "towers": self.team_stats["CHAOS"]["TurretKilled"],
                "dragons": self.team_stats["CHAOS"]["DragonKill"],
                "barons": self.team_stats["CHAOS"]["BaronKill"],
            }
        }


class FileRename:
    def __init__(self,save_folder, file_prefix):
        self.folder = save_folder
        self.file_name = file_prefix

    def rename(self,rename_file):
        try:
            new_file_name = os.path.join(self.folder,self.file_name + datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + ".mp4")
            os.rename(rename_file, new_file_name)
            #print(f"ファイル名を変更しました: {rename_file} -> {new_file_name}", flush=True)
            return new_file_name
        except Exception as e:
            play_error_sound()  # エラー音を鳴らす
            logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
            print(f"ファイル名の変更に失敗しました: {e}", flush=True)


################ 関数定義 ################

def play_error_sound():
    """Windows標準のエラー音を再生"""
    try:
        winsound.MessageBeep(winsound.MB_ICONHAND)
    except Exception:
        pass


# 修正：load_settings の引数にベースパスを追加
def load_settings(base_path=None):
    if base_path is None:
        base_path = get_base_path()
    settings = []
    settings_file = base_path / 'env' / 'settings.csv'
    with open(settings_file, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            category = row.get('category', '').strip()
            variable = row.get('variable', '').strip()
            value = row.get('value', '').strip()
            if category and variable:
                settings.append((category, variable, value))
    return settings

def debug_print(debug_mode,text):
    if debug_mode:
        print(text,flush=True)

async def trigger_event(event_functions,event_name, *args, **kwargs):
    for func in event_functions.get(event_name, []):
        await _call_event_function(func, *args, **kwargs)

def is_new_game_snapshot(previous, current):
    if not isinstance(previous, dict) or not isinstance(current, dict):
        return False
    previous_time = previous.get("gameData", {}).get("gameTime")
    current_time = current.get("gameData", {}).get("gameTime")
    previous_events = previous.get("events", {}).get("Events", [])
    return (
        isinstance(previous_time, (int, float))
        and isinstance(current_time, (int, float))
        and current_time < previous_time
        and any(event.get("EventName") == "GameEnd" for event in previous_events)
    )

async def handle_player_kda_events(event_functions, obsadpt, lolapi,
                                   current_game_state, current_player_data,
                                   previous_player_data, game_time):
    for attribute, event_name, label in (
            ("kills", "onKill", "キル"),
            ("deaths", "onDeath", "デス"),
            ("assists", "onAssist", "アシスト")):
        value = getattr(current_player_data, attribute)
        if value > getattr(previous_player_data, attribute):
            print(f"{label}数が増加！現在の{label}数: {value} / 試合時間 {datetime.timedelta(seconds=int(game_time))}", flush=True)
            await trigger_event(event_functions, event_name, obsadpt, lolapi,
                                current_game_state, current_player_data)

async def handle_game_lifecycle_event(event_name, event_functions, obsadpt, lolapi,
                                      current_game_state, current_player_data):
    if event_name == "GameStart" and not current_game_state.game_active:
        print("ゲーム開始イベントを検知しました。", flush=True)
        current_game_state.game_active = True
        await trigger_event(
            event_functions, "onStart", obsadpt, lolapi,
            current_game_state, current_player_data
        )
        return "started"

    if event_name == "GameEnd" and current_game_state.game_active:
        print("ゲーム終了イベントを検知しました。", flush=True)
        await trigger_event(
            event_functions, "onEnd", obsadpt, lolapi,
            current_game_state, current_player_data
        )
        current_game_state.game_active = False
        return "ended"

    return None

async def _call_event_function(func, *args, **kwargs):
    try:
        if inspect.iscoroutinefunction(func):
            await func(*args, **kwargs)
        else:
            func(*args, **kwargs)
    except Exception as e:
        play_error_sound()  # エラー音を鳴らす
        logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
        print(f"イベント関数の呼び出し失敗: {e}")

def get_base_path():
    if getattr(sys, 'frozen', False):
        # PyInstaller 実行時（onefile/onedir）の一時展開ディレクトリを返す
        return pathlib.Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent))
    else:
        # スクリプト実行時
        return pathlib.Path(__file__).resolve().parent

def setup_logger():
    # 実行ファイルのあるディレクトリを取得
    if getattr(sys, 'frozen', False):
        base_path = pathlib.Path(sys.executable).parent
    else:
        base_path = pathlib.Path(__file__).parent

    # log フォルダの作成
    log_dir = base_path / "log"
    log_dir.mkdir(exist_ok=True)

    # 時分秒付きのログファイル名
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = log_dir / f"log_{timestamp}.log"

    # ログ設定
    logging.basicConfig(
        filename=str(log_file),
        level=logging.ERROR,  # DEBUGレベルで詳細も記録
        format="%(asctime)s [%(levelname)s] %(message)s",
        encoding="utf-8"
    )

    # 標準出力にもログを出す場合
    console = logging.StreamHandler()
    console.setLevel(logging.DEBUG)
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    console.setFormatter(formatter)
    logging.getLogger().addHandler(console)



    logging.info("ログ初期化完了")

# CSV読み込み: itemID -> {"name": ..., "total_gold": ...}
def load_item_map(filepath=None):

    if filepath is None:
        base_path = get_base_path()
        filepath = base_path / 'env' / 'item_list.csv'
    else:
        filepath = Path(filepath)
            
    item_map = {}
    with open(filepath, newline='', encoding='utf-8') as csvfile:
        reader = csv.DictReader(csvfile)
        for row in reader:
            try:
                item_id = int(row["itemID"])
            except Exception:
                continue
            item_map[item_id] = {
                "name": row.get("name", row.get("displayName", "")),
                "total_gold": int(row.get("total_gold", row.get("price", 0) or 0))
            }
    return item_map

def build_player_data(players_data,item_map):
    # custmとかでロール選択できないときの暫定pos対応
    pre_position ={
        1:"TOP",
        2:"JUNGLE",
        3:"MIDDLE",
        4:"BOTTOM",
        5:"UTILITY"
    }
    order_count = 0
    chaos_count = 0

    player_dict = {}
    for player in players_data:
        riotid = player.get("summonerName", "Unknown")

        if riotid == "Unknown" or riotid is None:
            continue

        champ_name = player.get("championName", "Unknown")
        position = player.get("position", "")
        team = player.get("team", "Unknown")
        items_raw = player.get("items", [])
        level = player.get("level","")
        scores = player.get("scores",[])

        items = []
        total_price = 0

        if position == "" or position is None or position == "NONE" or position == "":
            if team == "ORDER":
                position = pre_position.get(order_count,"")
            else:
                position = pre_position.get(chaos_count,"")


        for item in items_raw:
            item_id = item.get("itemID")
            meta = item_map.get(item_id, {})
            item_name = meta.get("name", item.get("displayName", "不明"))
            price = meta.get("total_gold", item.get("price", 0))
            count = item.get("count", 1)
            slot = item.get("slot", -1)
            total_price += price * count  # 合計に加算！
            
            items.append({
                "itemID": item_id,
                "itemName": item_name,
                "count": count,
                "slot": slot,
                "price": price
            })
            

        player_dict[riotid] = {
            "championName": champ_name,
            "position":     position,
            "team":         team,
            "items":        items,
            "total_price":  total_price,
            "level":        level,
            "scores":       scores
        }
        if team == "ORDER":
            order_count += 1
        else:
            chaos_count += 1
    return player_dict

################ 関数定義 ################

# app = Flask(__name__)
# CORS(app)  # CORS対応を有効化
# current_game_state = Game_State()
# structured_data = {}

# @app.get("/score")
# def score():
#     return jsonify(current_game_state.to_dict())

# @app.get("/players")
# def players():
#     return jsonify(structured_data)

# # serve the scoreboard HTML directly so users can open via http
# from flask import send_from_directory

# @app.get("/scoreboard.html")
# def serve_scoreboard():
#     # this assumes scoreboard.html is in the same directory as this script
#     base = get_base_path()
#     try: 
#         return send_from_directory(str(base), "scoreboard.html")
#     except Exception as e:
#         return f"Error serving file: {e}", 404



# --- LoLRecordのメイン処理 ---
async def lolrecord_main(settings_str,event_functions, is_running):
    global current_game_state
    global structured_data

    base_dir = get_base_path()
    item_map = load_item_map()
    

    # ... LoLRecordのループ処理 ...

    # ログ設定
    print("ログ設定",flush=True)
    setup_logger()

    # debugの有無を判定
    print("デバッグモード確認",flush=True)
    debug_mode = os.path.exists(os.path.join(os.path.dirname(sys.argv[0]), "debug"))


    # ステータスを保持する変数の作成
    current_game_state = Game_State()
    current_player_data = Player_Data()
    previous_player_data = Player_Data()

    ## ループ前処理
    print("LoLRecordの初期化中...",flush=True)

    #　引数の取得
    if settings_str is not None:
        current_settings = json.loads(settings_str)
        debug_print(debug_mode,current_settings)
    else:
        print("引数がありません",flush=True)


    # WebSocketサーバーの設定
    host = "localhost"
    port = current_settings['port']
    password = current_settings['password']

    # LeagueofLegendsのAPI URL
    API_URL = current_settings['API_URL']


    print("LoLRecord起動",flush=True)

    #url検証なし
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    ## OBSに接続
    obsadpt=OBSAdpter(host, port, password)
    obsadpt.connect()

    # OBS接続確認
    if obsadpt.ws is None:
        print("OBSへの接続に失敗しました。LoLRecordを終了します。",flush=True)
        play_error_sound()  # エラー音を鳴らす
        return

    # LoLのAPIクライアントを初期化
    lolapi = LiveClientDataAPI(API_URL)

    print("ライブラリ読み込み",flush=True)


    lib_path = get_base_path() / "lib"
    sys.path.insert(0, str(lib_path))  # モジュール検索パスに追加

    ## initialize呼び出し
    await trigger_event(event_functions,"initialize", obsadpt,current_settings)

    end_tasks = []

    async def cancel_end_handlers():
        for task in end_tasks:
            if not task.done():
                task.cancel()
        if end_tasks:
            await asyncio.gather(*end_tasks, return_exceptions=True)
            end_tasks.clear()

    async def start_end_handlers():
        await cancel_end_handlers()
        api_snapshot = copy.deepcopy(lolapi)
        state_snapshot = copy.deepcopy(current_game_state)
        player_snapshot = copy.deepcopy(current_player_data)
        for func in event_functions.get("onEnd", []):
            end_tasks.append(asyncio.create_task(
                _call_event_function(func, obsadpt, api_snapshot, state_snapshot, player_snapshot)
            ))
        await asyncio.sleep(0)

    async def watch_stop_request():
        while is_running():
            await asyncio.sleep(0.1)
        await trigger_event(event_functions, "onStopRequested", obsadpt, lolapi,
                            current_game_state, current_player_data)
        await cancel_end_handlers()

    stop_watcher = asyncio.create_task(watch_stop_request())
    
    try:
        # ループを開始
        print("ゲームの監視を開始します...",flush=True)
        api_failure_count = 0
        while is_running():
            #RiotAPIからデータ取得
            api_data = await asyncio.to_thread(lolapi.GetApiData)
            if not is_running():
                break

            #RiotAPIが取得できたら
            if api_data:
                previous_failure_count = api_failure_count
                api_failure_count = 0

                # spectateの監視用にactivePlayerの取得確認
                try:
                    #
                    active_data = api_data.get('activePlayer')
                    if 'error' in active_data:
                        current_game_state.spectate_mode = True
                except KeyError as e:
                    play_error_sound()  # エラー音を鳴らす
                    logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
                    print("アクティブプレイヤーデータが見つかりません。",flush=True)


                # ゲーム情報をロードpy
                lolapi.LoadGameInfo()
                new_game_snapshot = not current_game_state.game_active and is_new_game_snapshot(
                    getattr(lolapi, "api_data_prev", None), api_data
                )
                if new_game_snapshot:
                    lolapi.eventID = -1
                new_events = lolapi.CheckNewEvent()

                if previous_failure_count >= 3 or new_game_snapshot:
                    await cancel_end_handlers()
                    await trigger_event(event_functions, "onNewGameDetected", obsadpt, lolapi,
                                        current_game_state, current_player_data)
                if current_game_state.game_active and any(
                    event.get("EventName") == "GameEnd" for event in new_events
                ):
                    await trigger_event(event_functions, "onEndDetected", obsadpt, lolapi,
                                        current_game_state, current_player_data)
                await trigger_event(event_functions, "onApiUpdate", obsadpt, True, new_events, 0)
                if not is_running():
                    break

                if not current_game_state.game_active and any(
                    not task.done() for task in end_tasks
                ):
                    await asyncio.sleep(1)
                    continue

                # LiveClientDataAPIが応答したらゲーム開始とみなす
                if not current_game_state.game_active:
                    await handle_game_lifecycle_event(
                        "GameStart", event_functions, obsadpt, lolapi,
                        current_game_state, current_player_data
                    )

                ## 前回状態更新
                # APIデータ保存
                api_data_prev = api_data

                # 前回データで更新
                previous_player_data = copy.deepcopy(current_player_data)

                ## 今回状態更新
                # 試合経過時間（秒）取得
                game_time = lolapi.GetGameDate()

                if not current_game_state.spectate_mode:
                    # 自身のプレイヤーデータを取得
                    champ_data = lolapi.GetPlyerByName(lolapi.player_summonerName)

                    # プレイヤーデータ更新
                    current_player_data.updata(active_data,champ_data)


                players_data = lolapi.GetAllPlayers()
                structured_data = build_player_data(players_data, item_map)

                current_game_state.structure = structured_data

                # teamGoldの更新
                current_game_state.team_stats["ORDER"]["teamGold"] = round(sum(player_data.get("total_price", 0) for player_data in structured_data.values() if player_data.get("team") == "ORDER")/1000,1)
                current_game_state.team_stats["CHAOS"]["teamGold"] = round(sum(player_data.get("total_price", 0) for player_data in structured_data.values() if player_data.get("team") == "CHAOS")/1000,1)

                if not current_game_state.spectate_mode:
                    await handle_player_kda_events(
                        event_functions, obsadpt, lolapi, current_game_state,
                        current_player_data, previous_player_data, game_time
                    )

                ## onLoop呼び出し
                await trigger_event(event_functions,"onLoop", obsadpt, lolapi,current_game_state,current_player_data)

                # イベントを検知
                for event in new_events:
                    if event['EventName'] == 'GameStart':
                        continue
                    elif event['EventName'] == 'GameEnd':
                        if current_game_state.game_active:
                            print("ゲーム終了イベントを検知しました。", flush=True)
                            await start_end_handlers()
                            current_game_state.reset()
                            current_player_data.reset()
                            previous_player_data.reset()
                            structured_data = {}
                            break
                    elif event['EventName'] == 'ChampionKill':
                        #print(f"キルイベント検知:{event}",flush=True)
                        # キルされたときの処理
                        event_name = event['EventName']
                        kill = lolapi.GetPlyerBriotIdGameName(event['KillerName'])
                        if kill is None:
                            print(f"Killデータが取得できません:{event}",flush=True)
                        else: 
                            team =kill['team']
                            current_game_state.team_stats[team][event_name] += 1
                            print(f"team{team}:{current_game_state.team_stats[team][event_name]}")
                        pass
                    
                    elif event['EventName'] == 'Multikill':
                        # マルチキルのときの処理
                        pass
                    
                    elif event['EventName'] == 'HordeKill':
                        # ヴォイドクラブを倒したときの処理
                        event_name = event['EventName']
                        kill = lolapi.GetPlyerBriotIdGameName(event['KillerName'])
                        if kill is None:
                            print(f"HordeKillデータが取得できません:{event}",flush=True)
                        else:
                            team =kill['team']
                            current_game_state.team_stats[team][event_name]+=1
                            print(f"{team}:{event_name}:{event['KillerName']}")
                        pass

                    elif event['EventName'] == 'TurretKilled':
                        # タワーを倒したときの処理
                        event_name = event['EventName']
                        kill = lolapi.GetPlyerBriotIdGameName(event['KillerName'])

                        if kill is None:
                            print(f"TurretKilledデータが取得できません:{event}",flush=True)
                        else:
                            team =kill['team']
                            current_game_state.team_stats[team][event_name]+=1
                            print(f"{team}:{event_name}:{event['KillerName']}:{current_game_state.team_stats[team][event_name]}")

                        pass

                    elif event['EventName'] == 'DragonKill':
                        # ドラゴンを倒したときの処理
                        event_name = event['EventName']
                        kill = lolapi.GetPlyerBriotIdGameName(event['KillerName'])
                        if kill is None:
                            print(f"DragonKillデータが取得できません:{event}",flush=True)
                        else:
                            team =kill['team']
                            current_game_state.team_stats[team][event_name]+=1
                            dragon_type = event.get("DragonType") or event.get("dragonType")
                            if dragon_type:
                                dragons = current_game_state.team_stats[team]["Dragons"]
                                empty_slots = [slot for slot, value in dragons.items() if not value]
                                if empty_slots:
                                    dragons[empty_slots[0]] = str(dragon_type)
                        pass

                    elif event['EventName'] == 'InhibKilled':
                        # インヒビターを倒したときの処理
                        #print(f"{event['KillerName']}がインヒビターを破壊しました！ / 試合時間 {datetime.timedelta(seconds=int(game_time))}",flush=True)
                        pass

                    elif event['EventName'] == 'BaronKill':
                        # バロンを倒したときの処理
                        event_name = event['EventName']
                        kill = lolapi.GetPlyerBriotIdGameName(event['KillerName'])
                        if kill is None:
                            print(f"BaronKillデータが取得できません:{event}",flush=True)
                        else:
                            team = kill['team']
                            current_game_state.team_stats[team][event_name]+=1
                            print(f"{team}:{event_name}:{event['KillerName']}")
                        pass

                    elif event['EventName'] == 'HeraldKill':
                        # リフトヘラルドを倒したときの処理
                        event_name = event['EventName']
                        kill = lolapi.GetPlyerBriotIdGameName(event['KillerName'])
                        if kill is None:
                            print(f"HeraldKillデータが取得できません:{event}",flush=True)
                        else:
                            team = kill['team']
                            current_game_state.team_stats[team][event_name]+=1
                            print(f"{team}:{event_name}:{event['KillerName']}")
                        
                        pass
                    elif event['EventName'] == 'AtakhanKill':
                        # アタカンを倒したときの処理
                        event_name = event['EventName']
                        kill = lolapi.GetPlyerBriotIdGameName(event['KillerName'])
                        if kill is None:
                            print(f"AtakhanKillデータが取得できません:{event}",flush=True)
                        else:
                            team =kill['team']
                            current_game_state.team_stats[team][event_name]+=1
                            print(f"{team}:{event_name}:{event['KillerName']}")
                        
                        pass
                    elif event['EventName'] == 'FirstBrick':
                        event_name = event['EventName']
                        kill = lolapi.GetPlyerBriotIdGameName(event['KillerName'])
                        if kill is None:
                            print(f"FirstBrickデータが取得できません:{event}",flush=True)
                        else:
                            team = kill['team']
                            print(f"{team}:{event_name}:{event['KillerName']}")

                    else:
                        print(f"不明なイベント:{event['EventName']}")
            
                    # 他のイベントを追加する場合はここに追加

            else:
                api_failure_count += 1
                if current_game_state.game_active and api_failure_count == 3:
                    await trigger_event(event_functions, "onEndDetected", obsadpt, lolapi,
                                        current_game_state, current_player_data)
                await trigger_event(event_functions, "onApiUpdate", obsadpt, False, [], api_failure_count)
                if not is_running():
                    break
                # 一時的な取得失敗と試合終了を区別する
                if current_game_state.game_active and api_failure_count >= 3:
                    print("ゲームが終了しました！",flush=True)

                    await start_end_handlers()

                    # 終了ハンドラー完了後に状態をリセット
                    current_game_state.reset()
                    current_player_data.reset()
                    previous_player_data.reset()
                    structured_data = {}
                    lolapi.reset()
                elif not current_game_state.game_active and api_failure_count >= 3:
                    lolapi.reset()




            await asyncio.sleep(1)
    except Exception as e:
        play_error_sound()  # エラー音を鳴らす
        logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
        print(f"メインループでエラーが発生しました: {e}",flush=True)
    if is_running():
        stop_watcher.cancel()
        try:
            await stop_watcher
        except asyncio.CancelledError:
            pass
        await trigger_event(event_functions, "onStopRequested", obsadpt, lolapi,
                            current_game_state, current_player_data)
        await cancel_end_handlers()
    else:
        await stop_watcher
    print("ゲームの監視を終了します...",flush=True)

    # もろもろリセット
    current_game_state.reset()
    current_player_data.reset()
    previous_player_data.reset()

    await trigger_event(event_functions,"onClose", obsadpt, lolapi,current_game_state,current_player_data)

    # 停止ボタンが押されたら
    print("処理が終了しました！",flush=True)


# def run_flask():
#     """Flaskサーバーをバックグラウンドで実行"""
#     app.run(host='localhost', port=5000, debug=False, use_reloader=False)

if __name__ == "__main__":
    # # Flaskサーバーをバックグラウンドスレッドで起動
    # flask_thread = threading.Thread(target=run_flask, daemon=True)
    # flask_thread.start()
    
    # メインUIをメインスレッドで起動
    root = tk.Tk()
    app_gui = App(root)
    root.mainloop()