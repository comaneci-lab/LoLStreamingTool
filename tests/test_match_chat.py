import sys
import asyncio
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import Mock, patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
from LoL_match_chat import (
    MatchChatManager, MatchChatSender, _TkConfirmDispatcher, messages_from_settings,
)


class FakeClient:
    def __init__(self, phases):
        self.phases = iter(phases)
        self.sent = []

    def gameflow_phase(self):
        return next(self.phases)

    def champ_select_conversation_id(self):
        return "c1"

    def send_message(self, cid, text):
        self.sent.append(text)
        return True


class MatchChatTest(unittest.TestCase):
    def test_sends_only_approved_once(self):
        client = FakeClient(["Matchmaking", "ReadyCheck", "ChampSelect", "ChampSelect"])
        s = MatchChatSender(["a", "b", " "], client=client,
                            confirm=lambda m, t: m == "a")
        for _ in range(4):
            s.poll_once()
        self.assertEqual(client.sent, ["a"])

    def test_messages_from_settings_are_numbered_and_ignore_blanks(self):
        settings = {
            "message_10": " ten ",
            "message_2": "two",
            "message_1": "",
            "message_timeout": "ignored",
        }
        self.assertEqual(messages_from_settings(settings), ["two", "ten"])

    def test_manager_loads_configured_messages_and_stops_sender(self):
        manager = MatchChatManager()
        manager.dispatcher = Mock()
        settings = {"message_2": "second", "message_1": "first"}
        with patch("LoL_match_chat.MatchChatSender") as sender_class:
            asyncio.run(manager.initialize(None, settings))
            sender_class.assert_called_once_with(
                ["first", "second"], confirm_channel=manager.dispatcher.channel)
            manager.sender.stop.assert_not_called()
            asyncio.run(manager.onStopRequested(None, None, None, None))
            sender_class.return_value.stop.assert_called_once_with()


class TkConfirmTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk is unavailable: {exc}")
        self.root.withdraw()
        self.dispatcher = _TkConfirmDispatcher(self.root)

    def tearDown(self):
        self.dispatcher.close()
        self.root.destroy()

    def wait_for(self, predicate):
        deadline = time.monotonic() + 3
        while not predicate() and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertTrue(predicate())

    def test_approval_cancels_timer_and_next_dialog_times_out(self):
        stop = threading.Event()
        results = []
        worker = threading.Thread(target=lambda: (
            results.append(self.dispatcher.channel.confirm("first", 10, stop)),
            results.append(self.dispatcher.channel.confirm("second", 1, stop)),
        ), daemon=True)
        worker.start()
        self.wait_for(lambda: self.dispatcher.window is not None)
        timer = self.dispatcher.timer
        frame = next(w for w in self.dispatcher.window.winfo_children() if isinstance(w, tk.Frame))
        frame.winfo_children()[0].invoke()
        self.assertNotIn(timer, self.root.tk.call("after", "info"))
        self.wait_for(lambda: len(results) == 2)
        worker.join(timeout=1)
        self.assertEqual(results, [True, False])

    def test_stop_dismisses_dialog_and_does_not_send(self):
        client = FakeClient([])
        sender = MatchChatSender(["hello"], client=client,
                                 confirm_channel=self.dispatcher.channel)
        worker = threading.Thread(target=sender._send_all, daemon=True)
        worker.start()
        self.wait_for(lambda: self.dispatcher.window is not None)
        timer = self.dispatcher.timer
        sender.stop()
        self.wait_for(lambda: self.dispatcher.window is None)
        worker.join(timeout=1)
        self.assertFalse(worker.is_alive())
        self.assertNotIn(timer, self.root.tk.call("after", "info"))
        self.assertEqual(client.sent, [])

    def test_close_cancels_pending_confirmation(self):
        stop = threading.Event()
        results = []
        worker = threading.Thread(
            target=lambda: results.append(self.dispatcher.channel.confirm("hello", 10, stop)),
            daemon=True)
        worker.start()
        self.wait_for(lambda: self.dispatcher.window is not None)
        timer = self.dispatcher.timer
        self.dispatcher.close()
        worker.join(timeout=1)
        self.assertEqual(results, [False])
        self.assertNotIn(timer, self.root.tk.call("after", "info"))
        self.assertFalse(self.dispatcher.channel.confirm("late", 10, stop))


if __name__ == "__main__":
    unittest.main()
