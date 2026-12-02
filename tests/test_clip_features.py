import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "lib"))

import LoLStreamingToolv2 as streaming
import LoL_clip as clip_module
from OBSAdpterv5 import OBSAdpter


class FakeOBS:
    def __init__(self):
        self.calls = []
        self.ws = SimpleNamespace(base_client=self)
        self.replay_path = ""

    def GetObsItemId(self, scene, name):
        return {"movie": 1, "frame": 2}.get(name)

    def StartReplayBuffer(self):
        self.calls.append(("start",))

    def StopReplayBuffer(self):
        self.calls.append(("stop",))

    def GetReplayFileName(self):
        return self.replay_path

    async def DelayedSave(self, delay):
        self.calls.append(("save",))
        return True

    def ClipReplay(self, scene, item_id, path, source):
        self.calls.append(("play", scene, item_id, path, source))

    def SetSceneItemEnabled(self, scene, item_id, enabled):
        self.calls.append(("visible", scene, item_id, enabled))

    def SetInputSettings(self, name, settings):
        self.calls.append(("input", name, settings))

    def req(self, name, data):
        self.calls.append(("status", data["inputName"]))
        return {"responseData": {"mediaState": "OBS_MEDIA_STATE_ENDED"}}


class ClipFeatureTests(unittest.IsolatedAsyncioTestCase):
    async def make_manager(self, obs, **overrides):
        manager = clip_module.LoLClipManager()
        settings = {
            "clip_delay": "0", "clip_id_name": "movie, frame",
            "clip_dir": tempfile.gettempdir(), "clip_prefix": "clip_",
            "game_scene_name": "game",
        }
        settings.update(overrides)
        await manager.initialize(obs, settings)
        return manager

    async def test_event_switches_and_disabled_event_does_not_cancel_save(self):
        obs = FakeOBS()
        manager = await self.make_manager(
            obs, replay_kill="false", replay_death="true", replay_assist="true"
        )
        await manager.onKill(obs, None, None, None)
        self.assertIsNone(manager.clip_task)
        await manager.onDeath(obs, None, None, None)
        task = manager.clip_task
        await manager.onKill(obs, None, None, None)
        self.assertIs(manager.clip_task, task)
        await task
        await manager.onAssist(obs, None, None, None)
        await manager.clip_task
        self.assertEqual(obs.calls.count(("save",)), 2)

    async def test_assist_state_and_dispatch(self):
        player = streaming.Player_Data()
        previous = streaming.Player_Data()
        active = {
            "level": 1, "championStats": {"attackDamage": 1, "abilityPower": 1},
            "abilities": {key: {"abilityLevel": 1} for key in ("Q", "W", "E", "R")},
        }
        player.updata(active, {"scores": {"kills": 0, "deaths": 0, "assists": 1}})
        calls = []

        async def on_assist(*args):
            calls.append("assist")

        await streaming.handle_player_kda_events(
            {"onAssist": [on_assist]}, None, None, None, player, previous, 1
        )
        self.assertEqual(calls, ["assist"])
        player.reset()
        self.assertEqual(player.assists, 0)

    async def test_source_names_and_replay_end_cleanup(self):
        obs = FakeOBS()
        manager = await self.make_manager(obs)
        manager._play_clip(obs, "replay.mp4")
        self.assertIn(("play", "game", 1, "replay.mp4", "movie"), obs.calls)
        self.assertIn(("visible", "game", 2, True), obs.calls)
        manager.replay_started_at -= 2
        await manager.onLoop(obs, None, None, None)
        self.assertIn(("status", "movie"), obs.calls)
        self.assertIn(("visible", "game", 1, False), obs.calls)
        self.assertIn(("visible", "game", 2, False), obs.calls)

    async def test_end_playback_and_deletion_are_independent(self):
        for play in (False, True):
            for delete in (False, True):
                with self.subTest(play=play, delete=delete), tempfile.TemporaryDirectory() as directory:
                    obs = FakeOBS()
                    manager = await self.make_manager(
                        obs, replay_at_game_end=str(play), delete_replays=str(delete)
                    )
                    path = Path(directory) / "clip.mp4"
                    path.write_bytes(b"replay")
                    manager.clip_list = [str(path)]
                    with patch.object(clip_module.asyncio, "sleep", return_value=None):
                        await manager.onEnd(obs, None, None, None)
                    self.assertEqual(any(call[0] == "play" for call in obs.calls), play)
                    self.assertEqual(path.exists(), not delete)
                    if delete:
                        self.assertLess(
                            obs.calls.index(("visible", "game", 1, False)),
                            obs.calls.index(("input", "movie", {"local_file": ""})),
                        )

    async def test_pending_save_is_processed_before_end(self):
        obs = FakeOBS()
        with tempfile.TemporaryDirectory() as directory:
            manager = await self.make_manager(
                obs, clip_dir=directory, replay_at_game_end="false",
                delete_replays="true"
            )
            api = SimpleNamespace(
                player_summonerName="player",
                GetPlyerByName=lambda name: {"position": "TOP", "championName": "Ahri"},
                GetAllPlayers=lambda: [],
            )
            await manager.onStart(obs, api, None, None)
            path = Path(directory) / "original.mp4"
            path.write_bytes(b"replay")
            obs.replay_path = str(path)
            await manager.onKill(obs, api, None, None)
            await manager.onEnd(obs, api, None, None)
            self.assertEqual(list(Path(directory).iterdir()), [])
            self.assertFalse(any(call[0] == "play" for call in obs.calls))

    async def test_rejects_bad_settings(self):
        obs = FakeOBS()
        with self.assertRaises(ValueError):
            await self.make_manager(obs, replay_kill="yes")
        with self.assertRaises(ValueError):
            await self.make_manager(obs, clip_id_name="movie,missing")

    async def test_obs_adapter_uses_configured_media_source(self):
        requests = []
        adapter = OBSAdpter("localhost", 4455, "")
        adapter.ws = SimpleNamespace(base_client=SimpleNamespace(
            req=lambda name, data: requests.append((name, data))
        ))
        adapter.ClipReplay("game", 1, "clip.mp4", "movie")
        self.assertEqual(requests[0][1]["inputName"], "movie")
        self.assertEqual(requests[0][1]["inputSettings"]["local_file"], "clip.mp4")

    async def test_obs_stop_record_returns_path_without_waiting(self):
        requests = []
        adapter = OBSAdpter("localhost", 4455, "")

        def request(name):
            requests.append(name)
            if name == "GetRecordStatus":
                return {"responseData": {"outputActive": True}}
            return {"requestStatus": {"result": True}, "responseData": {"outputPath": "game.mp4"}}

        adapter.ws = SimpleNamespace(base_client=SimpleNamespace(req=request))
        started = asyncio.get_running_loop().time()
        self.assertEqual(adapter.StopRecord(), "game.mp4")
        self.assertLess(asyncio.get_running_loop().time() - started, 1)
        self.assertEqual(requests, ["GetRecordStatus", "StopRecord"])

    async def test_playback_error_does_not_delete_replays(self):
        obs = FakeOBS()
        manager = await self.make_manager(obs, delete_replays="true")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clip.mp4"
            path.write_bytes(b"replay")
            manager.clip_list = [str(path)]
            with patch.object(obs, "ClipReplay", side_effect=RuntimeError("OBS error")):
                with self.assertRaises(RuntimeError):
                    await manager.onEnd(obs, None, None, None)
            self.assertTrue(path.exists())
            self.assertIn(("visible", "game", 2, False), obs.calls)

    async def test_cancelled_end_playback_preserves_replay_files(self):
        obs = FakeOBS()
        manager = await self.make_manager(obs, delete_replays="true")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clip.mp4"
            path.write_bytes(b"replay")
            manager.clip_list = [str(path)]
            playing = asyncio.Event()

            async def wait_for_cancel(*args):
                manager._play_clip(obs, str(path))
                playing.set()
                await asyncio.sleep(30)

            with patch.object(manager, "play_clips_by_duration", side_effect=wait_for_cancel):
                task = asyncio.create_task(manager.onEnd(obs, None, None, None))
                await playing.wait()
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            self.assertTrue(path.exists())
            self.assertEqual(manager.clip_list, [])
            self.assertIn(("visible", "game", 1, False), obs.calls)

    async def test_media_error_does_not_delete_replays(self):
        obs = FakeOBS()
        manager = await self.make_manager(obs, delete_replays="true")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clip.mp4"
            path.write_bytes(b"replay")
            manager.clip_list = [str(path)]
            with patch.object(obs, "req", return_value={
                "responseData": {"mediaState": "OBS_MEDIA_STATE_ERROR"}
            }), patch.object(clip_module.asyncio, "sleep", return_value=None):
                with self.assertRaises(RuntimeError):
                    await manager.onEnd(obs, None, None, None)
            self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
