import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "lib"))

import LoLStreamingToolv2 as streaming
import LoL_AI_Comment as commentary
import htc_display
import LoL_json as json_module
import LoL_clip as clip_module
import LoL_record as record_module
import LoL_scene_switch as scene_module
from LiveClientDataAPI import LiveClientDataAPI


class MigrationTests(unittest.TestCase):
    def test_latest_kill_or_death_replaces_pending_clip_save(self):
        manager = clip_module.LoLClipManager()
        manager.clip_delay = 0.02

        class FakeOBS:
            def __init__(self):
                self.saved = 0

            async def DelayedSave(self, delay):
                await asyncio.sleep(delay)
                self.saved += 1
                return True

        obs = FakeOBS()

        async def run_saves():
            await manager.onKill(obs, None, None, None)
            first_task = manager.clip_task
            await asyncio.sleep(0.005)
            await manager.onDeath(obs, None, None, None)
            latest_task = manager.clip_task
            await asyncio.sleep(0.03)
            self.assertTrue(first_task.cancelled())
            self.assertTrue(latest_task.done())

        asyncio.run(run_saves())
        self.assertEqual(obs.saved, 1)

    def test_clip_loop_does_not_wait_for_pending_save(self):
        manager = clip_module.LoLClipManager()
        manager.clip_state = False

        async def run_loop():
            manager.clip_task = asyncio.create_task(asyncio.sleep(0.1))
            await manager.onLoop(None, None, None, None)
            self.assertFalse(manager.clip_task.done())
            manager.clip_task.cancel()
            try:
                await manager.clip_task
            except asyncio.CancelledError:
                pass

        asyncio.run(run_loop())

    def test_game_lifecycle_events_control_start_and_end_handlers(self):
        state = streaming.Game_State()
        player = streaming.Player_Data()
        calls = []

        async def on_start(*args):
            calls.append("start")

        async def on_end(*args):
            calls.append("end")

        event_functions = {"onStart": [on_start], "onEnd": [on_end]}
        lifecycle_args = (event_functions, None, None, state, player)

        async def run_lifecycle():
            await streaming.handle_game_lifecycle_event("GameStart", *lifecycle_args)
            await streaming.handle_game_lifecycle_event("GameStart", *lifecycle_args)
            await streaming.handle_game_lifecycle_event("GameEnd", *lifecycle_args)
            await streaming.handle_game_lifecycle_event("GameEnd", *lifecycle_args)

        asyncio.run(run_lifecycle())
        self.assertEqual(calls, ["start", "end"])
        self.assertFalse(state.game_active)

    def test_scene_switch_trigger_combinations_and_duplicate_events(self):
        async def run_case(start_trigger, end_trigger):
            manager = scene_module.LoLSceneSwitchManager()
            settings = {
                "scene_start_trigger": start_trigger,
                "scene_end_trigger": end_trigger,
                "scene_start_name": "Game",
                "scene_end_name": "Lobby",
            }
            calls = []

            def request(name, data):
                calls.append((name, data["sceneName"]))
                return {"requestStatus": {"result": True}}

            obs = SimpleNamespace(ws=SimpleNamespace(base_client=SimpleNamespace(req=request)))
            await manager.initialize(obs, settings)
            await manager.onApiUpdate(obs, False, [], 3)
            await manager.onApiUpdate(obs, True, [], 0)
            self.assertEqual(len(calls), 1 if start_trigger == "api" else 0)
            await manager.onApiUpdate(obs, True, [{"EventName": "GameStart"}], 0)
            await manager.onApiUpdate(obs, True, [{"EventName": "GameStart"}], 0)
            await manager.onApiUpdate(obs, False, [], 1)
            await manager.onApiUpdate(obs, True, [{"EventName": "GameEnd"}], 0)
            await manager.onApiUpdate(obs, True, [{"EventName": "GameEnd"}], 0)
            await manager.onApiUpdate(obs, True, [], 0)
            self.assertEqual(len(calls), 2 if end_trigger == "event" else 1)
            await manager.onApiUpdate(obs, False, [], 1)
            await manager.onApiUpdate(obs, False, [], 2)
            self.assertEqual(len(calls), 2 if end_trigger == "event" else 1)
            await manager.onApiUpdate(obs, False, [], 3)
            await manager.onApiUpdate(obs, False, [], 4)
            self.assertEqual(calls, [
                ("SetCurrentProgramScene", "Game"),
                ("SetCurrentProgramScene", "Lobby"),
            ])
            await manager.onApiUpdate(obs, True, [{"EventName": "GameStart"}], 0)
            self.assertEqual(calls[-1], ("SetCurrentProgramScene", "Game"))
            self.assertEqual(len(calls), 3)

        for start in ("api", "event"):
            for end in ("api", "event"):
                with self.subTest(start=start, end=end):
                    asyncio.run(run_case(start, end))

    def test_scene_switch_retries_failed_obs_request(self):
        async def run_case():
            manager = scene_module.LoLSceneSwitchManager()
            settings = {
                "scene_start_trigger": "event",
                "scene_end_trigger": "event",
                "scene_start_name": "Game",
                "scene_end_name": "Lobby",
            }
            calls = []

            def send(name, data):
                calls.append(data["sceneName"])
                return {"requestStatus": {"result": len(calls) != 1}}

            obs = SimpleNamespace(ws=SimpleNamespace(base_client=SimpleNamespace(req=send)))
            await manager.initialize(obs, settings)
            with self.assertRaises(RuntimeError):
                await manager.onApiUpdate(obs, True, [{"EventName": "GameStart"}], 0)
            await manager.onApiUpdate(obs, True, [], 0)
            await manager.onApiUpdate(obs, True, [{"EventName": "GameEnd"}], 0)
            self.assertEqual(calls, ["Game", "Game", "Lobby"])

        asyncio.run(run_case())

    def test_scene_switch_rejects_invalid_configuration(self):
        manager = scene_module.LoLSceneSwitchManager()
        settings = {
            "scene_start_trigger": "api",
            "scene_end_trigger": "event",
            "scene_start_name": "Game",
            "scene_end_name": "",
        }
        with self.assertRaises(ValueError):
            asyncio.run(manager.initialize(None, settings))
        settings["scene_end_name"] = "Lobby"
        settings["scene_start_trigger"] = "invalid"
        with self.assertRaises(ValueError):
            asyncio.run(manager.initialize(None, settings))

    def test_scene_switch_event_end_does_not_fall_back_to_api_failure(self):
        async def run_case():
            calls = []
            obs = SimpleNamespace(ws=SimpleNamespace(base_client=SimpleNamespace(
                req=lambda name, data: (
                    calls.append(data["sceneName"]) or
                    {"requestStatus": {"result": True}}
                )
            )))
            manager = scene_module.LoLSceneSwitchManager()
            await manager.initialize(obs, {
                "scene_start_trigger": "api",
                "scene_end_trigger": "event",
                "scene_start_name": "Game",
                "scene_end_name": "Lobby",
            })
            await manager.onApiUpdate(obs, True, [], 0)
            await manager.onApiUpdate(obs, False, [], 3)
            self.assertEqual(calls, ["Game"])

        asyncio.run(run_case())

    def test_scene_end_delay_is_cancelled_on_new_game_or_manual_stop(self):
        async def run_case(stop_manually):
            calls = []
            obs = SimpleNamespace(ws=SimpleNamespace(base_client=SimpleNamespace(
                req=lambda name, data: (
                    calls.append(data["sceneName"]) or
                    {"requestStatus": {"result": True}}
                )
            )))
            manager = scene_module.LoLSceneSwitchManager()
            await manager.initialize(obs, {
                "scene_start_trigger": "api",
                "scene_end_trigger": "event",
                "scene_start_name": "Game",
                "scene_end_name": "Lobby",
                "scene_end_delay": "0.05",
            })
            await manager.onApiUpdate(obs, True, [], 0)
            await manager.onApiUpdate(obs, True, [{"EventName": "GameEnd"}], 0)
            await manager.onApiUpdate(obs, True, [{"EventName": "GameEnd"}], 0)
            self.assertEqual(calls, ["Game"])
            if stop_manually:
                await manager.onStopRequested(obs, None, None, None)
            else:
                await manager.onNewGameDetected(obs, None, None, None)
                await manager.onApiUpdate(obs, True, [{"EventName": "GameStart"}], 0)
            await asyncio.sleep(0.07)
            self.assertNotIn("Lobby", calls)
            self.assertEqual(calls, ["Game"] if stop_manually else ["Game", "Game"])

        for manual in (False, True):
            with self.subTest(manual=manual):
                asyncio.run(run_case(manual))

    def test_scene_end_delay_runs_without_additional_api_updates(self):
        async def run_case():
            calls = []
            obs = SimpleNamespace(ws=SimpleNamespace(base_client=SimpleNamespace(
                req=lambda name, data: (
                    calls.append(data["sceneName"]) or
                    {"requestStatus": {"result": True}}
                )
            )))
            manager = scene_module.LoLSceneSwitchManager()
            await manager.initialize(obs, {
                "scene_start_trigger": "api",
                "scene_end_trigger": "api",
                "scene_start_name": "Game",
                "scene_end_name": "Lobby",
                "scene_end_delay": "0.03",
            })
            await manager.onApiUpdate(obs, True, [], 0)
            started_at = asyncio.get_running_loop().time()
            await manager.onApiUpdate(obs, False, [], 3)
            self.assertEqual(calls, ["Game"])
            await asyncio.wait_for(manager.pending_end, 1)
            self.assertGreaterEqual(asyncio.get_running_loop().time() - started_at, 0.03)
            self.assertEqual(calls, ["Game", "Lobby"])

        asyncio.run(run_case())

    def test_record_delay_snapshots_names_and_does_not_block_end_handler(self):
        async def run_case():
            calls = []
            active = [True]
            obs = SimpleNamespace(
                GetRecordStatus=lambda: {"responseData": {"outputActive": active[0]}},
                StopRecord=lambda: (calls.append("stop"), active.__setitem__(0, False), "game.mp4")[2],
            )
            players = [
                {"riotId": "p", "position": "TOP", "championName": "Ahri"},
                {"riotId": "e", "position": "TOP", "championName": "Lux"},
            ]
            api = SimpleNamespace(
                player_summonerName="p",
                GetPlyerByName=lambda player: players[0] if players else None,
                GetAllPlayers=lambda: players,
            )
            manager = record_module.LoLRecordManager()
            await manager.initialize(obs, {
                "file_dir": "videos", "file_prefix": "LoL_", "record_end_delay": "0.03"
            })
            rename = AsyncMock()
            with patch.object(manager, "_rename_recording", rename):
                await manager.onStart(obs, api, None, None)
                started_at = asyncio.get_running_loop().time()
                await manager.onEndDetected(obs, api, None, None)
                await manager.onEnd(obs, api, None, None)
                players.clear()
                self.assertEqual(calls, [])
                await asyncio.wait_for(manager.pending_stop[0], 1)
                self.assertGreaterEqual(asyncio.get_running_loop().time() - started_at, 0.03)
                await asyncio.sleep(0)
                self.assertEqual(calls, ["stop"])
                rename.assert_awaited_once_with("game.mp4", ("Ahri", "Lux"))
                await manager.onClose(obs, api, None, None)

        asyncio.run(run_case())

    def test_pending_recording_stops_once_on_manual_stop_or_new_game(self):
        async def run_case(stop_manually):
            calls = []
            active = [True]

            def stop():
                calls.append("stop")
                active[0] = False
                return "game.mp4"

            def start():
                calls.append("start")
                active[0] = True

            obs = SimpleNamespace(
                GetRecordStatus=lambda: {"responseData": {"outputActive": active[0]}},
                StopRecord=stop,
                StartRecord=start,
            )
            player = {"riotId": "p", "position": "TOP", "championName": "Ahri"}
            api = SimpleNamespace(
                player_summonerName="p",
                GetPlyerByName=lambda name: player,
                GetAllPlayers=lambda: [player],
            )
            manager = record_module.LoLRecordManager()
            await manager.initialize(obs, {
                "file_dir": "videos", "file_prefix": "LoL_", "record_end_delay": "0.05"
            })
            with patch.object(manager, "_rename_recording", new_callable=AsyncMock):
                await manager.onStart(obs, api, None, None)
                await manager.onEndDetected(obs, api, None, None)
                if stop_manually:
                    await manager.onStopRequested(obs, api, None, None)
                else:
                    await manager.onNewGameDetected(obs, api, None, None)
                    await manager.onStart(obs, api, None, None)
                await asyncio.sleep(0.07)
                self.assertEqual(calls, ["stop"] if stop_manually else ["stop", "start"])
                if not stop_manually:
                    await manager.onStopRequested(obs, api, None, None)
                await manager.onClose(obs, api, None, None)

        for manual in (False, True):
            with self.subTest(manual=manual):
                asyncio.run(run_case(manual))

    def test_end_delay_rejects_negative_and_nonfinite_values(self):
        async def run_case(value):
            record = record_module.LoLRecordManager()
            scene = scene_module.LoLSceneSwitchManager()
            with self.assertRaises(ValueError):
                await record.initialize(None, {
                    "file_dir": "videos", "file_prefix": "LoL_", "record_end_delay": value
                })
            with self.assertRaises(ValueError):
                await scene.initialize(None, {
                    "scene_start_trigger": "api", "scene_end_trigger": "event",
                    "scene_start_name": "Game", "scene_end_name": "Lobby",
                    "scene_end_delay": value,
                })

        for value in ("-1", "nan", "inf"):
            with self.subTest(value=value):
                asyncio.run(run_case(value))

    def test_new_game_during_end_handlers_stops_old_recording_and_cancels_scene(self):
        async def run_case():
            calls = []
            running = [True]
            started = [0]
            loop_times = []
            cancelled = asyncio.Event()
            player = {"riotId": "p", "position": "TOP", "championName": "Ahri"}

            class FakeAPI:
                def __init__(self):
                    self.player_summonerName = "p"
                    self.snapshots = [
                        {"activePlayer": {"error": "spectator"},
                         "gameData": {"gameTime": 1},
                         "events": {"Events": [{"EventID": 0, "EventName": "GameStart"}]}},
                        {"activePlayer": {"error": "spectator"},
                         "gameData": {"gameTime": 100},
                         "events": {"Events": [{"EventID": 0, "EventName": "GameStart"},
                                               {"EventID": 1, "EventName": "GameEnd"}]}},
                        {"activePlayer": {"error": "spectator"},
                         "gameData": {"gameTime": 101},
                         "events": {"Events": [{"EventID": 0, "EventName": "GameStart"},
                                               {"EventID": 1, "EventName": "GameEnd"}]}},
                        {"activePlayer": {"error": "spectator"},
                         "gameData": {"gameTime": 2},
                         "events": {"Events": [{"EventID": 0, "EventName": "GameStart"}]}},
                    ]
                    self.index = 0
                    self.api_data = None
                    self.api_data_prev = None
                    self.eventID = -1

                def GetApiData(self):
                    self.api_data_prev = self.api_data
                    self.api_data = self.snapshots[self.index]
                    self.index += 1
                    return self.api_data

                def LoadGameInfo(self):
                    pass

                GetEvents = LiveClientDataAPI.GetEvents
                CheckNewEvent = LiveClientDataAPI.CheckNewEvent

                def GetGameDate(self):
                    return 1

                def GetAllPlayers(self):
                    return [player]

                def GetPlyerByName(self, name):
                    return player

                def reset(self):
                    self.api_data = None

            class FakeOBS:
                def __init__(self):
                    self.active = False
                    self.ws = SimpleNamespace(base_client=SimpleNamespace(req=self.request))

                def connect(self):
                    pass

                def request(self, name, data):
                    calls.append(("scene", data["sceneName"]))
                    return {"requestStatus": {"result": True}}

                def GetRecordStatus(self):
                    return {"responseData": {"outputActive": self.active}}

                def StartRecord(self):
                    calls.append(("record", "start"))
                    self.active = True

                def StopRecord(self):
                    calls.append(("record", "stop"))
                    self.active = False
                    return "game.mp4"

            obs = FakeOBS()
            record = record_module.LoLRecordManager()
            scene = scene_module.LoLSceneSwitchManager()
            await record.initialize(obs, {
                "file_dir": "videos", "file_prefix": "LoL_", "record_end_delay": "30",
            })
            await scene.initialize(obs, {
                "scene_start_trigger": "api", "scene_end_trigger": "event",
                "scene_start_name": "Game", "scene_end_name": "Lobby",
                "scene_end_delay": "30",
            })

            async def long_end(*args):
                try:
                    await asyncio.sleep(30)
                finally:
                    cancelled.set()

            async def stop_after_second_start(*args):
                started[0] += 1
                if started[0] == 2:
                    running[0] = False

            async def on_loop(obsadpt, api, *args):
                loop_times.append(api.api_data["gameData"]["gameTime"])

            events = {
                "onNewGameDetected": [record.onNewGameDetected, scene.onNewGameDetected],
                "onEndDetected": [record.onEndDetected],
                "onApiUpdate": [scene.onApiUpdate],
                "onStart": [record.onStart, stop_after_second_start],
                "onLoop": [on_loop],
                "onEnd": [long_end, record.onEnd],
                "onStopRequested": [record.onStopRequested, scene.onStopRequested],
                "onClose": [record.onClose, scene.onClose],
            }
            settings = '{"port": "4455", "password": "", "API_URL": "local"}'
            with patch.object(record, "_rename_recording", new_callable=AsyncMock), \
                    patch.object(streaming, "load_item_map", return_value={}), \
                    patch.object(streaming, "setup_logger"), \
                    patch.object(streaming, "OBSAdpter", return_value=obs), \
                    patch.object(streaming, "LiveClientDataAPI", side_effect=lambda url: FakeAPI()), \
                    patch.object(streaming, "build_player_data", return_value={}):
                await asyncio.wait_for(
                    streaming.lolrecord_main(settings, events, lambda: running[0]), 8
                )
            self.assertTrue(cancelled.is_set())
            self.assertNotIn(101, loop_times)
            self.assertEqual(calls, [
                ("scene", "Game"), ("record", "start"),
                ("record", "stop"), ("scene", "Game"),
                ("record", "start"), ("record", "stop"),
            ])

        asyncio.run(run_case())

    def test_manual_stop_interrupts_in_progress_end_handler(self):
        async def run_case():
            running = [True]
            started = asyncio.Event()
            stopped = asyncio.Event()
            cancelled = asyncio.Event()
            other_end = asyncio.Event()
            obs = SimpleNamespace(ws=object(), connect=lambda: None)

            class FakeAPI:
                def __init__(self):
                    self.count = 0

                def GetApiData(self):
                    self.count += 1
                    return {"activePlayer": {"error": "spectator"}}

                def LoadGameInfo(self):
                    pass

                def CheckNewEvent(self):
                    return [{"EventName": "GameStart" if self.count == 1 else "GameEnd"}]

                def GetGameDate(self):
                    return 1

                def GetAllPlayers(self):
                    return []

            async def long_end(*args):
                started.set()
                try:
                    await asyncio.sleep(30)
                finally:
                    cancelled.set()

            async def other_end_handler(*args):
                other_end.set()

            async def on_stop(*args):
                stopped.set()

            events = {
                "onEnd": [long_end, other_end_handler],
                "onStopRequested": [on_stop],
            }
            settings = '{"port": "4455", "password": "", "API_URL": "local"}'
            with patch.object(streaming, "load_item_map", return_value={}), \
                    patch.object(streaming, "setup_logger"), \
                    patch.object(streaming, "OBSAdpter", return_value=obs), \
                    patch.object(streaming, "LiveClientDataAPI", side_effect=lambda url: FakeAPI()), \
                    patch.object(streaming, "build_player_data", return_value={}):
                task = asyncio.create_task(
                    streaming.lolrecord_main(settings, events, lambda: running[0])
                )
                await asyncio.wait_for(started.wait(), 3)
                await asyncio.wait_for(other_end.wait(), 1)
                running[0] = False
                await asyncio.wait_for(stopped.wait(), 1)
                await asyncio.wait_for(cancelled.wait(), 1)
                await asyncio.wait_for(task, 3)

        asyncio.run(run_case())

    def test_scene_switch_receives_api_updates_without_game_start_event(self):
        async def run_case():
            calls = []
            obs = SimpleNamespace(
                ws=SimpleNamespace(base_client=SimpleNamespace(
                    req=lambda name, data: (
                        calls.append(data["sceneName"]) or
                        {"requestStatus": {"result": True}}
                    )
                )),
                connect=lambda: None,
            )
            api = SimpleNamespace(
                GetApiData=lambda: next(responses),
                LoadGameInfo=lambda: None,
                CheckNewEvent=lambda: [],
                GetGameDate=lambda: 1,
                GetAllPlayers=lambda: [],
                reset=lambda: None,
            )
            manager = scene_module.LoLSceneSwitchManager()
            await manager.initialize(obs, {
                "scene_start_trigger": "api",
                "scene_end_trigger": "api",
                "scene_start_name": "Game",
                "scene_end_name": "Lobby",
            })
            responses = iter([{"activePlayer": {"error": "spectator"}}, None, None, None])
            settings = '{"port": "4455", "password": "", "API_URL": "local"}'
            real_sleep = asyncio.sleep

            async def fast_sleep(delay):
                await real_sleep(0)

            with patch.object(streaming, "load_item_map", return_value={}), \
                    patch.object(streaming, "setup_logger"), \
                    patch.object(streaming, "OBSAdpter", return_value=obs), \
                    patch.object(streaming, "LiveClientDataAPI", return_value=api), \
                    patch.object(streaming, "build_player_data", return_value={}), \
                    patch.object(streaming.asyncio, "sleep", side_effect=fast_sleep):
                await streaming.lolrecord_main(
                    settings, {"onApiUpdate": [manager.onApiUpdate]}, lambda: len(calls) < 2
                )
            self.assertEqual(calls, ["Game", "Lobby"])

        asyncio.run(run_case())

    def test_check_new_event_includes_event_id_zero_once(self):
        api = LiveClientDataAPI("https://127.0.0.1")
        api.api_data = {
            "events": {"Events": [{"EventID": 0, "EventName": "GameStart"}]}
        }
        self.assertEqual(len(api.CheckNewEvent()), 1)
        self.assertEqual(api.CheckNewEvent(), [])

    def test_new_game_snapshot_after_end_reenables_start_event_without_api_gap(self):
        previous = {
            "gameData": {"gameTime": 1200},
            "events": {"Events": [{"EventID": 50, "EventName": "GameEnd"}]},
        }
        current = {
            "gameData": {"gameTime": 2},
            "events": {"Events": [{"EventID": 0, "EventName": "GameStart"}]},
        }
        self.assertTrue(streaming.is_new_game_snapshot(previous, current))
        self.assertFalse(streaming.is_new_game_snapshot(current, current))
        self.assertFalse(streaming.is_new_game_snapshot(
            {"gameData": {"gameTime": 1200}, "events": {"Events": []}}, current
        ))
        api = LiveClientDataAPI("local")
        api.api_data = current
        api.eventID = 50
        if streaming.is_new_game_snapshot(previous, current):
            api.eventID = -1
        self.assertEqual(api.CheckNewEvent(), [{"EventID": 0, "EventName": "GameStart"}])

    def test_json_start_uses_player_summoner_name(self):
        manager = json_module.LoLJsonManager()
        manager.file_dir = tempfile.gettempdir()
        manager.player_name = "Player"
        api = SimpleNamespace(
            player_summonerName="riot-id",
            player_name="Player",
            api_data={"gameData": {}},
            GetPlyerByName=lambda riot_id: {"position": "TOP", "championName": "Ahri"},
            GetAllPlayers=lambda: [
                {"position": "TOP", "riotId": "riot-id", "championName": "Ahri"},
                {"position": "TOP", "riotId": "enemy-id", "championName": "Lux"},
            ],
        )
        with patch.object(json_module, "filewrite") as write:
            asyncio.run(manager.onStart(None, api, SimpleNamespace(), SimpleNamespace()))
            write.assert_called_once()

    def test_json_initializes_without_player_name_setting(self):
        manager = json_module.LoLJsonManager()
        asyncio.run(manager.initialize(None, {"file_dir": "videos"}))
        self.assertEqual(manager.file_dir, "videos")

    def test_record_uses_live_riot_id_for_file_rename(self):
        manager = record_module.LoLRecordManager()
        settings = {"file_dir": "videos", "file_prefix": "LoL_"}
        api = SimpleNamespace(
            player_summonerName="Player#123",
            GetPlyerByName=lambda riot_id: (
                {"position": "TOP", "championName": "Ahri"}
                if riot_id == "Player#123" else None
            ),
            GetAllPlayers=lambda: [
                {"position": "TOP", "riotId": "Player#123", "championName": "Ahri"},
                {"position": "TOP", "riotId": "Enemy#456", "championName": "Lux"},
            ],
        )
        obs = SimpleNamespace(
            GetRecordStatus=lambda: {"responseData": {"outputActive": True}},
            StopRecord=lambda: "original.mp4",
        )

        async def run_recording():
            await manager.initialize(obs, settings)
            await manager.onStart(obs, api, None, None)
            await manager.onEnd(obs, api, None, None)
            await manager.onClose(obs, api, None, None)

        with patch.object(record_module.os, "rename") as rename, \
                patch.object(record_module.asyncio, "sleep", new_callable=AsyncMock):
            asyncio.run(run_recording())
        self.assertEqual(rename.call_args.args[0], "original.mp4")
        self.assertTrue(Path(rename.call_args.args[1]).name.startswith("LoL_AhrivsLux_"))

    def test_live_api_reset_clears_previous_snapshot(self):
        api = LiveClientDataAPI("https://127.0.0.1")
        api.api_data = {"gameData": {"gameTime": 10}}
        api.api_data_prev = {"gameData": {"gameTime": 9}}
        api.reset()
        self.assertIsNone(api.api_data)
        self.assertIsNone(api.api_data_prev)

    def test_module_and_checkbox_states_use_project_directory(self):
        app = streaming.App.__new__(streaming.App)
        app.module_vars = {"example": SimpleNamespace(get=lambda: True)}
        app.checkbox_vars = {"example": SimpleNamespace(get=lambda: False)}
        original_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as project, tempfile.TemporaryDirectory() as cwd:
            try:
                os.chdir(cwd)
                with patch.object(app, "get_base_path", return_value=Path(project)):
                    app.save_module_states()
                    app.save_checkbox_states()
                    self.assertEqual(app.load_module_states(), {"example": True})
                    self.assertEqual(app.load_checkbox_states(), {"example": False})
                self.assertFalse((Path(cwd) / "env").exists())
            finally:
                os.chdir(original_cwd)

    def test_commentary_reads_local_key_and_prompts(self):
        with tempfile.TemporaryDirectory() as project:
            base = Path(project)
            (base / "key").mkdir()
            (base / "test").mkdir()
            (base / "key" / "groq_api_key.txt").write_text("test-key", encoding="utf-8")
            (base / "test" / "SYSTEM_PROMPT.txt").write_text("prompt", encoding="utf-8")
            with patch.object(commentary, "get_base_path", return_value=base), \
                    patch.object(commentary, "OpenAI") as client:
                client.return_value.chat.completions.create.return_value.choices = [
                    SimpleNamespace(message=SimpleNamespace(content=" result "))
                ]
                self.assertEqual(commentary.fileread(None, "SYSTEM_PROMPT.txt"), "prompt")
                self.assertEqual(commentary.generate_commentary("", "", "", "model", "", []), "result")
                self.assertEqual(client.call_args.kwargs["api_key"], "test-key")
                commentary.filewrite(None, "output", "Loop")
                self.assertEqual((base / "test" / "LoL_.txt").read_text(encoding="utf-8"), "output")

    def test_spreadsheet_uses_project_key(self):
        with tempfile.TemporaryDirectory() as project:
            base = Path(project)
            (base / "key").mkdir()
            (base / "key" / "htc_spreadsheet_id.txt").write_text("example-id", encoding="utf-8")
            with patch.object(htc_display, "get_base_path", return_value=base), \
                    patch.object(htc_display.ServiceAccountCredentials, "from_json_keyfile_name",
                                 return_value=object()) as load_key, \
                    patch.object(htc_display.gspread, "authorize") as authorize, \
                    patch.object(htc_display, "build"):
                worksheet = authorize.return_value.open_by_key.return_value.worksheet.return_value
                worksheet.get_all_values.return_value = [["champion"]]
                worksheet._properties = {"sheetId": 1}
                htc_display.filter_spreadsheet("champion")
                authorize.return_value.open_by_key.assert_called_once_with("example-id")
            self.assertEqual(load_key.call_args.args[0], base / "key" / "service_account.json")


if __name__ == "__main__":
    unittest.main()
