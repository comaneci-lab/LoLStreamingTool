import asyncio
import copy
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import LoL_AI_Comment as commentary


def sample_data():
    return {
        "gameData": {"gameTime": 500, "gameMode": "CLASSIC", "mapName": "Map11"},
        "allPlayers": [
            {"team": "ORDER", "riotIdGameName": "Blue", "championName": "Ahri",
             "position": "MIDDLE", "level": 9,
             "scores": {"kills": 3, "deaths": 1, "assists": 2, "creepScore": 90},
             "items": [{"itemID": 1052, "displayName": "Book", "count": 1}]},
            {"team": "CHAOS", "riotIdGameName": "Red", "championName": "Lux",
             "position": "", "level": 8,
             "scores": {"kills": 1, "deaths": 3, "assists": 0, "creepScore": 80},
             "items": []},
        ],
        "events": {"Events": [
            {"EventID": 1, "EventName": "DragonKill", "EventTime": 200,
             "KillerName": "Blue", "DragonType": "Air"},
            {"EventID": 2, "EventName": "ChampionKill", "EventTime": 450,
             "KillerName": "Red", "VictimName": "Blue"},
            {"EventID": 3, "EventName": "TurretKilled", "EventTime": 490,
             "KillerName": "Minion"},
        ]},
    }


class SnapshotTests(unittest.TestCase):
    def test_snapshot_and_recent_events_preserve_known_and_unknown_facts(self):
        snapshot = commentary.build_commentary_snapshot(sample_data())
        payload = json.loads(commentary.commentary_input(snapshot, None, -1))
        current = payload["current"]
        self.assertEqual(current["teams"]["ORDER"]["kills"], 3)
        self.assertEqual(current["teams"]["ORDER"]["objectives_attributed"]["dragons"], 1)
        self.assertEqual(current["unattributed_objectives"]["towers"], 1)
        self.assertEqual(current["teams"]["ORDER"]["players"][0]["cs"], 90)
        self.assertIsNone(current["teams"]["CHAOS"]["players"][0]["position"])
        self.assertNotIn("gold", current["teams"]["ORDER"])
        self.assertEqual([event["id"] for event in payload["recent_events"]], [2, 3])
        self.assertEqual(payload["recent_events"][0]["team"], "CHAOS")
        self.assertIsNone(payload["recent_events"][1]["team"])

        payload = json.loads(commentary.commentary_input(snapshot, current, 1))
        self.assertEqual([event["id"] for event in payload["recent_events"]], [2, 3])
        self.assertEqual(payload["previous"], current)

    def test_missing_scores_and_ambiguous_names_are_not_invented(self):
        data = sample_data()
        data["allPlayers"][0]["scores"].pop("kills")
        data["allPlayers"][1]["riotIdGameName"] = "Blue"
        data["allPlayers"][1]["summonerName"] = "Blue"
        snapshot = commentary.build_commentary_snapshot(data)
        self.assertIsNone(snapshot["teams"]["ORDER"]["kills"])
        self.assertEqual(snapshot["unattributed_objectives"]["dragons"], 1)
        self.assertIsNone(snapshot["events"][0]["team"])

    def test_prompt_request_contains_event_data(self):
        with patch.object(commentary, "OpenAI") as client, \
                patch.object(Path, "read_text", return_value="key"):
            client.return_value.chat.completions.create.return_value.choices = [
                SimpleNamespace(message=SimpleNamespace(content="comment"))
            ]
            payload = commentary.commentary_input(commentary.build_commentary_snapshot(sample_data()), None, -1)
            commentary.generate_commentary("system", "base", "", "model", payload, [])
            messages = client.return_value.chat.completions.create.call_args.kwargs["messages"]
            self.assertIn('"event":"ChampionKill"', messages[1]["content"])


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_overlapping_tasks_and_next_snapshot_uses_successful_baseline(self):
        manager = commentary.LoL_AI_Comment()
        manager.url = ""
        manager.model = "model"
        manager.commentary_interval = 60
        manager.display_interbal = 0
        manager.scene_name = "scene"
        manager.item_id = 1
        manager.active = True
        api = SimpleNamespace(api_data=sample_data())
        obs = SimpleNamespace(SetSceneItemEnabled=lambda *args: None)
        inputs = []

        def generate(system, base, url, model, text_state, events):
            inputs.append(json.loads(text_state))
            return "comment"

        with patch.object(commentary, "generate_commentary", side_effect=generate), \
                patch.object(commentary, "filewrite"):
            manager.schedule_commentary(api, obs)
            first = manager.commentary_task
            api.api_data["allPlayers"][0]["scores"]["kills"] = 4
            manager.schedule_commentary(api, obs)
            self.assertIs(manager.commentary_task, first)
            await first
            self.assertEqual(inputs[0]["current"]["teams"]["ORDER"]["kills"], 3)
            self.assertEqual(manager.eventID, 3)
            api.api_data["events"]["Events"].append({
                "EventID": 4, "EventName": "BaronKill", "EventTime": 510, "KillerName": "Blue",
            })
            manager.schedule_commentary(api, obs)
            await manager.commentary_task
            self.assertEqual(inputs[1]["previous"]["teams"]["ORDER"]["kills"], 3)
            self.assertEqual(inputs[1]["current"]["teams"]["ORDER"]["kills"], 4)
            self.assertEqual([event["id"] for event in inputs[1]["recent_events"]], [4])

    async def test_failure_retains_events_for_retry(self):
        manager = commentary.LoL_AI_Comment()
        manager.url = ""
        manager.model = "model"
        manager.display_interbal = 0
        manager.scene_name = "scene"
        manager.item_id = 1
        manager.active = True
        api = SimpleNamespace(api_data=copy.deepcopy(sample_data()))
        obs = SimpleNamespace(SetSceneItemEnabled=lambda *args: None)
        with patch.object(commentary, "generate_commentary", side_effect=RuntimeError("failed")), \
                patch.object(commentary, "filewrite"):
            manager.schedule_commentary(api, obs)
            with self.assertRaises(RuntimeError):
                await manager.commentary_task
            self.assertEqual(manager.eventID, -1)
            self.assertIsNone(manager.previous_game_state)
        api.api_data["gameData"]["gameTime"] = 750
        with patch.object(commentary, "generate_commentary", return_value="comment") as generate, \
                patch.object(commentary, "filewrite"):
            manager.schedule_commentary(api, obs)
            await manager.commentary_task
            payload = json.loads(generate.call_args.args[4])
            self.assertEqual([event["id"] for event in payload["recent_events"]], [2, 3])
            await manager.onEnd(obs, api, None, None)
            self.assertFalse(manager.active)

    async def test_end_cancels_pending_commentary(self):
        manager = commentary.LoL_AI_Comment()
        manager.active = True
        entered = asyncio.Event()

        async def pending():
            entered.set()
            await asyncio.sleep(30)

        manager.commentary_task = asyncio.create_task(pending())
        await entered.wait()
        task = manager.commentary_task
        with patch.object(commentary, "filewrite"):
            await manager.onEnd(None, None, None, None)
        self.assertTrue(task.cancelled())
        self.assertFalse(manager.active)


if __name__ == "__main__":
    unittest.main()
