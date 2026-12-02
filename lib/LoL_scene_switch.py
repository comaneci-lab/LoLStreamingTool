import asyncio
import logging
import math


class LoLSceneSwitchManager:
    def __init__(self):
        self.configured = False
        self.pending_end = None
        self.stopping = False
        self._reset()

    def _reset(self):
        self.in_session = False
        self.game_ended = False
        self.start_requested = False
        self.start_switched = False
        self.end_requested = False
        self.end_switched = False

    async def onSetup(self):
        return {
            ("LoL_scene_switch", "scene_start_trigger", "api"),
            ("LoL_scene_switch", "scene_end_trigger", "api"),
            ("LoL_scene_switch", "scene_start_name", "LoL_game"),
            ("LoL_scene_switch", "scene_end_name", ""),
            ("LoL_scene_switch", "scene_end_delay", "0"),
        }

    async def initialize(self, obsadpt, settings):
        self.configured = False
        self._reset()
        start_trigger = settings["scene_start_trigger"].strip().lower()
        end_trigger = settings["scene_end_trigger"].strip().lower()
        start_name = settings["scene_start_name"].strip()
        end_name = settings["scene_end_name"].strip()
        end_delay = float(settings.get("scene_end_delay", "0"))
        if start_trigger not in ("api", "event") or end_trigger not in ("api", "event"):
            raise ValueError("シーン切替のトリガーには api または event を指定してください")
        if not start_name or not end_name:
            raise ValueError("シーン切替の開始・終了シーン名を指定してください")
        if not math.isfinite(end_delay) or end_delay < 0:
            raise ValueError("scene_end_delay は0以上の有限な秒数を指定してください")
        self.start_trigger = start_trigger
        self.end_trigger = end_trigger
        self.start_name = start_name
        self.end_name = end_name
        self.end_delay = end_delay
        self.pending_end = None
        self.stopping = False
        self.configured = True

    def _switch_scene(self, obsadpt, scene_name):
        result = obsadpt.ws.base_client.req(
            "SetCurrentProgramScene", {"sceneName": scene_name}
        )
        status = result["requestStatus"]
        if not status["result"]:
            raise RuntimeError(f"OBSシーン切替に失敗しました: {scene_name}: {status}")
        print(f"OBSシーンを切り替えました: {scene_name}", flush=True)

    @staticmethod
    def _report_task_error(task):
        if not task.cancelled():
            error = task.exception()
            if error is not None:
                logging.error("終了シーンへの切替に失敗しました",
                              exc_info=(type(error), error, error.__traceback__))
                print(f"終了シーンへの切替に失敗しました: {error}", flush=True)

    async def _delayed_end(self, obsadpt, deadline):
        await asyncio.sleep(max(0, deadline - asyncio.get_running_loop().time()))
        self._switch_scene(obsadpt, self.end_name)
        self.end_switched = True

    async def _cancel_pending_end(self):
        if self.pending_end is not None:
            task = self.pending_end
            self.pending_end = None
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    async def onNewGameDetected(self, obsadpt, lolapi, current_game_state, current_player_data):
        if self.stopping:
            return
        await self._cancel_pending_end()
        if self.game_ended:
            self._reset()

    async def onStopRequested(self, obsadpt, lolapi, current_game_state, current_player_data):
        self.stopping = True
        await self._cancel_pending_end()

    async def onClose(self, obsadpt, lolapi, current_game_state, current_player_data):
        await self.onStopRequested(obsadpt, lolapi, current_game_state, current_player_data)

    async def onApiUpdate(self, obsadpt, api_available, new_events, failure_count):
        if not self.configured or self.stopping:
            return

        if api_available:
            if not self.in_session and self.pending_end is not None:
                await self._cancel_pending_end()
                self._reset()
            self.in_session = True
            event_names = {event.get("EventName") for event in new_events}
            if "GameEnd" in event_names:
                self.game_ended = True
                if self.end_trigger == "event":
                    self.end_requested = True
            if not self.game_ended and (
                self.start_trigger == "api" or "GameStart" in event_names
            ):
                self.start_requested = True
        elif self.in_session and failure_count >= 3 and self.end_trigger == "api":
            self.end_requested = True

        if self.start_requested and not self.start_switched and not self.game_ended:
            self._switch_scene(obsadpt, self.start_name)
            self.start_switched = True
        if self.end_requested and not self.end_switched:
            if self.end_delay == 0:
                self._switch_scene(obsadpt, self.end_name)
                self.end_switched = True
            elif self.pending_end is None or self.pending_end.done():
                deadline = asyncio.get_running_loop().time() + self.end_delay
                self.pending_end = asyncio.create_task(self._delayed_end(obsadpt, deadline))
                self.pending_end.add_done_callback(self._report_task_error)

        if not api_available and failure_count >= 3:
            self._reset()
