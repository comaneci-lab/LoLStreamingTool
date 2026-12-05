import sys
import asyncio
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
from LoL_match_chat import MatchChatManager, MatchChatSender, messages_from_settings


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
        settings = {"message_2": "second", "message_1": "first"}
        with patch("LoL_match_chat.MatchChatSender") as sender_class:
            asyncio.run(manager.initialize(None, settings))
            sender_class.assert_called_once_with(["first", "second"])
            manager.sender.stop.assert_not_called()
            asyncio.run(manager.onStopRequested(None, None, None, None))
            sender_class.return_value.stop.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
