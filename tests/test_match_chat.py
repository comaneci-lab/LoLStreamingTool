import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
from LoL_match_chat import MatchChatSender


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


if __name__ == "__main__":
    unittest.main()
