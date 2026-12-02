import asyncio
import datetime
import logging
import math
import os
from pathlib import Path


class LoLRecordManager:
    def __init__(self):
        print("録画マネージャー初期化", flush=True)
        self.pending_stop = None
        self.rename_tasks = set()
        self.end_handled = False
        self.stopping = False
        self.player_name = None

    async def onSetup(self):
        return {
            ('LoL_record', 'file_dir', str(Path.home() / 'Videos')),
            ('LoL_record', 'file_prefix', 'LoL_'),
            ('LoL_record', 'record_end_delay', '0'),
        }

    async def initialize(self, obsadpt, settings):
        delay = float(settings.get('record_end_delay', '0'))
        if not math.isfinite(delay) or delay < 0:
            raise ValueError("record_end_delay は0以上の有限な秒数を指定してください")
        self.file_dir = settings['file_dir']
        self.file_prefix = settings['file_prefix']
        self.record_end_delay = delay
        self.pending_stop = None
        self.rename_tasks = set()
        self.end_handled = False
        self.stopping = False
        self.player_name = None

    def _record_names(self, lolapi):
        champ_data = lolapi.GetPlyerByName(self.player_name)
        all_players = lolapi.GetAllPlayers()
        if not champ_data or not all_players:
            print("録画の名前変更に必要なプレイヤー情報を取得できません。", flush=True)
            return None
        position = champ_data.get("position")
        champion = champ_data.get("championName")
        if not position or not champion:
            print("録画の名前変更に必要なプレイヤー情報が不完全です。", flush=True)
            return None
        opponents = [
            p for p in all_players
            if p.get("position") == position and p.get("riotId") != self.player_name
        ]
        return champion, opponents[0].get("championName", "Unknown") if opponents else "Unknown"

    @staticmethod
    def _report_task_error(task):
        if not task.cancelled():
            error = task.exception()
            if error is not None:
                logging.error("録画の終了処理に失敗しました",
                              exc_info=(type(error), error, error.__traceback__))
                print(f"録画の終了処理に失敗しました: {error}", flush=True)

    async def _rename_recording(self, filename, names):
        await asyncio.sleep(5)
        if names is None:
            print(f"録画ファイル名を変更せず保存しました: {filename}", flush=True)
            return
        champ_name, enemy_name = names
        new_file_name = os.path.join(
            self.file_dir,
            self.file_prefix + champ_name + "vs" + enemy_name + "_"
            + datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + ".mp4",
        )
        os.rename(filename, new_file_name)
        print(new_file_name, flush=True)

    def _stop_recording(self, obsadpt, names):
        status = obsadpt.GetRecordStatus()
        if not status["responseData"]["outputActive"]:
            print("録画は既に終了しています。", flush=True)
            return
        filename = obsadpt.StopRecord()
        if not filename:
            raise RuntimeError("録画ファイルの保存先を取得できませんでした")
        print("録画を終了しました。", flush=True)
        task = asyncio.create_task(self._rename_recording(filename, names))
        self.rename_tasks.add(task)
        task.add_done_callback(self._report_task_error)
        task.add_done_callback(self.rename_tasks.discard)

    async def _delayed_stop(self, obsadpt, names, deadline):
        await asyncio.sleep(max(0, deadline - asyncio.get_running_loop().time()))
        self._stop_recording(obsadpt, names)

    async def _finish_pending_stop(self, obsadpt):
        if self.pending_stop is not None:
            task, names = self.pending_stop
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                self._stop_recording(obsadpt, names)
            elif not task.cancelled() and task.exception() is not None:
                self._stop_recording(obsadpt, names)
            self.pending_stop = None

    async def onNewGameDetected(self, obsadpt, lolapi, current_game_state, current_player_data):
        if not self.stopping:
            await self._finish_pending_stop(obsadpt)

    async def onStart(self, obsadpt, lolapi, current_game_state, current_player_data):
        if self.stopping:
            return
        await self._finish_pending_stop(obsadpt)
        self.end_handled = False
        self.player_name = lolapi.player_summonerName
        record_status = obsadpt.GetRecordStatus()
        if record_status["responseData"]['outputActive']:
            print("録画は既に開始しています。", flush=True)
        else:
            obsadpt.StartRecord()
            print("録画を開始しました。", flush=True)

    async def onEndDetected(self, obsadpt, lolapi, current_game_state, current_player_data):
        if self.stopping or self.end_handled:
            return
        names = self._record_names(lolapi)
        if self.record_end_delay == 0:
            self._stop_recording(obsadpt, names)
        else:
            deadline = asyncio.get_running_loop().time() + self.record_end_delay
            task = asyncio.create_task(self._delayed_stop(obsadpt, names, deadline))
            task.add_done_callback(self._report_task_error)
            self.pending_stop = task, names
        self.end_handled = True

    async def onEnd(self, obsadpt, lolapi, current_game_state, current_player_data):
        await self.onEndDetected(obsadpt, lolapi, current_game_state, current_player_data)

    async def onStopRequested(self, obsadpt, lolapi, current_game_state, current_player_data):
        self.stopping = True
        if self.pending_stop is not None:
            await self._finish_pending_stop(obsadpt)
        elif not self.end_handled:
            names = self._record_names(lolapi) if self.player_name else None
            self._stop_recording(obsadpt, names)
            self.end_handled = True

    async def onClose(self, obsadpt, lolapi, current_game_state, current_player_data):
        await self.onStopRequested(obsadpt, lolapi, current_game_state, current_player_data)
        if self.rename_tasks:
            await asyncio.gather(*self.rename_tasks, return_exceptions=True)
