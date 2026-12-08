"""LCU API でマッチ成立を検知し、事前設定したチャット文を確認の上で送信するライブラリ。

フロー: ReadyCheck(マッチ成立) -> ChampSelect(チャット可能) に入ったら
各チャット文ごとに確認ダイアログを表示し、承認されたものだけ送信する。
タイムアウト(秒)内に操作が無ければキャンセル扱い。
"""
import base64
import logging
import queue
import re
import subprocess
import threading
from pathlib import Path

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
logger = logging.getLogger(__name__)

DEFAULT_LOCKFILE_PATHS = [
    r"C:\Riot Games\League of Legends\lockfile",
    "/Applications/League of Legends.app/Contents/LoL/lockfile",
]


class LCUClient:
    def __init__(self, lockfile_path=None):
        self.lockfile_path = lockfile_path
        self.port = None
        self.session = requests.Session()
        self.session.verify = False

    def _read_lockfile(self):
        paths = [self.lockfile_path] if self.lockfile_path else DEFAULT_LOCKFILE_PATHS
        for p in paths:
            if p and Path(p).exists():
                _, _, port, password, protocol = Path(p).read_text().strip().split(":")[:5]
                return port, password, protocol
        return self._from_process()

    @staticmethod
    def _from_process():
        try:
            if subprocess.os.name == "nt":
                out = subprocess.check_output(
                    ["wmic", "process", "where", "name='LeagueClientUx.exe'",
                     "get", "commandline"], text=True, stderr=subprocess.DEVNULL)
            else:
                out = subprocess.check_output(["ps", "-ax", "-o", "command"], text=True)
        except Exception:
            return None
        port = re.search(r"--app-port=(\d+)", out)
        token = re.search(r"--remoting-auth-token=([\w-]+)", out)
        if port and token:
            return port.group(1), token.group(1), "https"
        return None

    def connect(self):
        info = self._read_lockfile()
        if not info:
            return False
        port, password, protocol = info
        self.port = port
        self.base = f"{protocol}://127.0.0.1:{port}"
        auth = base64.b64encode(f"riot:{password}".encode()).decode()
        self.session.headers["Authorization"] = f"Basic {auth}"
        return True

    def request(self, method, path, **kw):
        return self.session.request(method, self.base + path, timeout=5, **kw)

    def gameflow_phase(self):
        r = self.request("GET", "/lol-gameflow/v1/gameflow-phase")
        return r.json() if r.ok else None

    def champ_select_conversation_id(self):
        r = self.request("GET", "/lol-chat/v1/conversations")
        if not r.ok:
            return None
        for c in r.json():
            if c.get("type") == "championSelect":
                return c.get("id")
        return None

    def send_message(self, conversation_id, text):
        r = self.request("POST", f"/lol-chat/v1/conversations/{conversation_id}/messages",
                         json={"body": text, "type": "chat"})
        return r.ok


class _ConfirmRequest:
    def __init__(self, message, timeout, stop):
        self.message = message
        self.timeout = timeout
        self.stop = stop
        self.done = threading.Event()
        self.ok = False


class _ConfirmChannel:
    def __init__(self):
        self.requests = queue.Queue()
        self.lock = threading.Lock()
        self.closed = False

    def confirm(self, message, timeout, stop):
        request = _ConfirmRequest(message, timeout, stop)
        with self.lock:
            if self.closed:
                return False
            self.requests.put(request)
        while not stop.is_set():
            if request.done.wait(0.1):
                return request.ok and not stop.is_set()
        return False

    def close(self):
        with self.lock:
            self.closed = True
            while True:
                try:
                    request = self.requests.get_nowait()
                except queue.Empty:
                    break
                request.done.set()


class _TkConfirmDispatcher:
    """確認画面とタイマーを Tk の所有スレッドでのみ操作する。"""

    def __init__(self, root):
        self.root = root
        self.channel = _ConfirmChannel()
        self.active = None
        self.window = None
        self.timer = None
        self.poll_timer = root.after(100, self._poll)

    def _poll(self):
        self.poll_timer = None
        if self.active is not None and self.active.stop.is_set():
            self._finish(False)
        if self.active is None:
            try:
                request = self.channel.requests.get_nowait()
            except queue.Empty:
                pass
            else:
                if request.stop.is_set():
                    request.done.set()
                else:
                    self.active = request
                    try:
                        self._show(request)
                    except Exception:
                        logger.exception("チャット送信確認画面の表示に失敗しました")
                        self._finish(False)
        self.poll_timer = self.root.after(100, self._poll)

    def _show(self, request):
        import tkinter as tk

        window = tk.Toplevel(self.root)
        self.window = window
        window.title("チャット送信確認")
        window.attributes("-topmost", True)
        tk.Label(window, text=f"次のチャットを送信しますか？\n\n{request.message}",
                 padx=20, pady=10).pack()
        countdown = tk.Label(window)
        countdown.pack()
        frame = tk.Frame(window)
        frame.pack(pady=10)
        tk.Button(frame, text="送信", width=10, command=lambda: self._finish(True)).pack(side="left", padx=5)
        tk.Button(frame, text="キャンセル", width=10, command=lambda: self._finish(False)).pack(side="left", padx=5)
        window.protocol("WM_DELETE_WINDOW", lambda: self._finish(False))

        def tick(remaining):
            self.timer = None
            if remaining <= 0:
                self._finish(False)
                return
            countdown.config(text=f"{remaining} 秒後に自動キャンセル")
            self.timer = window.after(1000, tick, remaining - 1)

        tick(int(request.timeout))

    def _finish(self, ok):
        if self.timer is not None:
            if self.window is None:
                raise RuntimeError("確認画面のタイマーに対応するウィンドウがありません")
            self.window.after_cancel(self.timer)
            self.timer = None
        if self.window is not None:
            self.window.destroy()
            self.window = None
        if self.active is not None:
            self.active.ok = ok and not self.active.stop.is_set()
            self.active.done.set()
            self.active = None

    def close(self):
        if self.poll_timer is not None:
            self.root.after_cancel(self.poll_timer)
            self.poll_timer = None
        self._finish(False)
        self.channel.close()


class MatchChatSender:
    """マッチ成立を監視し、確認後にチャット文を送信する。

    messages: 送信候補のチャット文リスト
    confirm_timeout: 確認の無操作タイムアウト秒
    confirm: (message, timeout) -> bool の関数
    """

    def __init__(self, messages, confirm_timeout=15, confirm=None,
                 poll_interval=1.0, lockfile_path=None, client=None,
                 confirm_channel=None):
        self.messages = [m for m in messages if m and m.strip()]
        self.confirm_timeout = confirm_timeout
        self.confirm = confirm
        self.poll_interval = poll_interval
        self.client = client or LCUClient(lockfile_path)
        self._stop = threading.Event()
        if self.confirm is None and confirm_channel is not None:
            self.confirm = lambda message, timeout: confirm_channel.confirm(message, timeout, self._stop)
        self._thread = None
        self._phase = None
        self._handled = False

    def start(self):
        self._thread = threading.Thread(target=self.run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def run(self):
        connected = False
        while not self._stop.is_set():
            try:
                if not connected:
                    connected = self.client.connect()
                if connected:
                    self.poll_once()
            except requests.RequestException:
                connected = False
            except Exception:
                logger.exception("match chat error")
            self._stop.wait(self.poll_interval)

    def poll_once(self):
        phase = self.client.gameflow_phase()
        if phase == self._phase:
            return
        self._phase = phase
        if phase == "ReadyCheck":
            self._handled = False
            logger.info("Match found")
        elif phase == "ChampSelect" and not self._handled:
            self._handled = True
            self._send_all()
        elif phase in ("None", "Lobby", "Matchmaking"):
            self._handled = False

    def _send_all(self):
        conv_id = None
        for _ in range(10):  # チャット部屋の作成待ち
            if self._stop.is_set():
                return
            conv_id = self.client.champ_select_conversation_id()
            if conv_id:
                break
            if self._stop.wait(0.5):
                return
        if not conv_id:
            logger.warning("champ select conversation not found")
            return
        for msg in self.messages:
            if self._stop.is_set():
                return
            if self.confirm is None:
                raise RuntimeError("チャット送信確認画面が設定されていません")
            if self.confirm(msg, self.confirm_timeout) and not self._stop.is_set():
                self.client.send_message(conv_id, msg)
            else:
                logger.info("cancelled: %s", msg)


def messages_from_settings(settings):
    """設定辞書から message_N の値を番号順に取得する。"""
    numbered_messages = []
    for key, value in settings.items():
        match = re.fullmatch(r"message_(\d+)", key)
        if match and value and value.strip():
            numbered_messages.append((int(match.group(1)), value.strip()))
    return [message for _, message in sorted(numbered_messages)]


class MatchChatManager:
    def __init__(self):
        self.sender = None
        self.dispatcher = None

    def set_ui_root(self, root):
        self.dispatcher = _TkConfirmDispatcher(root)

    def close_ui(self):
        if self.dispatcher is not None:
            self.dispatcher.close()

    async def onSetup(self):
        return {("LoL_match_chat", "message_1", "")}

    async def initialize(self, obsadpt, settings):
        messages = messages_from_settings(settings)
        if messages:
            if self.dispatcher is None:
                raise RuntimeError("チャット送信確認画面が設定されていません")
            self.sender = MatchChatSender(messages, confirm_channel=self.dispatcher.channel)
            self.sender.start()

    async def onStopRequested(self, obsadpt, lolapi, current_game_state,
                              current_player_data):
        self._stop_sender()

    async def onClose(self, obsadpt, lolapi, current_game_state,
                      current_player_data):
        self._stop_sender()

    def _stop_sender(self):
        if self.sender is not None:
            self.sender.stop()
            self.sender = None
