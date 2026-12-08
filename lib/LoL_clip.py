import os
import datetime
import asyncio
import time
from pathlib import Path

class LoLClipManager:
    def __init__(self):
        print("クリップマネージャー初期化",flush=True)
        self.clip_task = None  # 非同期タスクの初期化
        self.clip_list = []
        self.replay_kill = True
        self.replay_death = True
        self.replay_assist = False
        self.replay_started_at = None
        self.movie_file_name = None
        self.movie_file_name_prev = None
        self.player_name = None

        return

    async def onSetup(self):
        add_settings = {
            ('LoL_clip', 'clip_delay', '3.0'),
            ('LoL_clip', 'clip_id_name', 'clip'),
            ('LoL_clip', 'clip_dir', str(Path.home() / 'Videos')),
            ('LoL_clip', 'clip_prefix', 'clip_'),
            ('LoL_clip', 'replay_kill', 'true'),
            ('LoL_clip', 'replay_death', 'true'),
            ('LoL_clip', 'replay_assist', 'false'),
            ('LoL_clip', 'replay_at_game_end', 'true'),
            ('LoL_clip', 'delete_replays', 'false'),
        }
        return add_settings

    @staticmethod
    def _read_bool(settings, key, default):
        value = settings.get(key, default).strip().lower()
        if value not in ('true', 'false'):
            raise ValueError(f"{key} は true または false を指定してください: {value}")
        return value == 'true'
    
    async def initialize(self,obsadpt,settings):
        self.clip_delay     = float(settings['clip_delay'])
        clip_names = [name.strip() for name in settings['clip_id_name'].split(',')]
        if not all(clip_names) or len(set(clip_names)) != len(clip_names):
            raise ValueError("clip_id_name には重複や空欄のないソース名を指定してください")
        self.clip_id_name = clip_names[0]
        self.clip_dir      = settings['clip_dir']
        self.clip_prefix    = settings['clip_prefix']
        self.game_scene_name = settings['game_scene_name']
        self.replay_kill = self._read_bool(settings, 'replay_kill', 'true')
        self.replay_death = self._read_bool(settings, 'replay_death', 'true')
        self.replay_assist = self._read_bool(settings, 'replay_assist', 'false')
        self.replay_at_game_end = self._read_bool(settings, 'replay_at_game_end', 'true')
        self.delete_replays = self._read_bool(settings, 'delete_replays', 'false')

        self.clip_item_ids = []
        for name in clip_names:
            item_id = obsadpt.GetObsItemId(self.game_scene_name, name)
            if item_id is None:
                raise ValueError(f"リプレイ用ソースが見つかりません: {self.game_scene_name} / {name}")
            self.clip_item_ids.append(item_id)

        self.clip_state = False
        self.replay_started_at = None

        obsadpt.StartReplayBuffer()

        return
    
    async def onStart(self,obsadpt, lolapi,current_game_state,current_player_data):
        # バグ対策のおまじない
        self.movie_file_name = obsadpt.GetReplayFileName()
        self.movie_file_name_prev=self.movie_file_name
        self.clip_task = None
        self.clip_state = False

        self.player_name = lolapi.player_summonerName
        return

    async def onKill(self,obsadpt,lolapi,current_game_state,current_player_data):
        if self.replay_kill:
            self._schedule_clip_save(obsadpt)

    async def onDeath(self,obsadpt,lolapi,current_game_state,current_player_data):
        if self.replay_death:
            self._schedule_clip_save(obsadpt)

    async def onAssist(self,obsadpt,lolapi,current_game_state,current_player_data):
        if self.replay_assist:
            self._schedule_clip_save(obsadpt)

    def _schedule_clip_save(self, obsadpt):
        if self.clip_task is not None and not self.clip_task.done():
            self.clip_task.cancel()
        self.clip_state = False
        self.clip_task = asyncio.create_task(obsadpt.DelayedSave(self.clip_delay))

    def _play_clip(self, obsadpt, clip):
        obsadpt.ClipReplay(self.game_scene_name, self.clip_item_ids[0], clip, self.clip_id_name)
        for item_id in self.clip_item_ids[1:]:
            obsadpt.SetSceneItemEnabled(self.game_scene_name, item_id, True)
        self.replay_started_at = time.monotonic()

    def _hide_replay(self, obsadpt):
        for item_id in self.clip_item_ids:
            obsadpt.SetSceneItemEnabled(self.game_scene_name, item_id, False)
        self.replay_started_at = None

    def _media_state(self, obsadpt):
        res = obsadpt.ws.base_client.req(
            "GetMediaInputStatus", {"inputName": self.clip_id_name}
        )
        state = res["responseData"]["mediaState"]
        if state not in ("OBS_MEDIA_STATE_PLAYING", "OBS_MEDIA_STATE_OPENING",
                         "OBS_MEDIA_STATE_BUFFERING", "OBS_MEDIA_STATE_ENDED"):
            raise RuntimeError(f"リプレイの再生が完了しませんでした: {self.clip_id_name}: {state}")
        return state

    async def onLoop(self,obsadpt,lolapi,current_game_state,current_player_data, play_immediately=True):
        if self.clip_task is not None and self.clip_task.done():
            try:
                self.clip_state = self.clip_task.result()
            except asyncio.CancelledError:
                self.clip_state = False
            self.clip_task = None

        # クリップの存在確認
        if self.clip_state:
            #BufferReplayのファイル名取得
            self.movie_file_name = obsadpt.GetReplayFileName()
                                
            # リプレイ再生確認
            # リプレイ保存からファイル名反映までのタイムラグがあるため、反映完了を監視
            if self.movie_file_name and self.movie_file_name != self.movie_file_name_prev and self.player_name:
                print(f"クリップ再生:{self.movie_file_name}:{self.movie_file_name_prev}",flush=True)

                # 録画ファイルのリネーム
                champ_data = lolapi.GetPlyerByName(self.player_name)
                position = champ_data["position"]
                allpalyers=lolapi.GetAllPlayers()
                taimen_data = [p for p in allpalyers if p["position"] == position and p["riotId"]!=self.player_name ]

                champ_name = champ_data['championName']
                
                if len(taimen_data) ==0:
                    enemy_name = "Unknown"
                else:
                    enemy_name = taimen_data[0]['championName']
                
                print(f"対面:{champ_name} vs {enemy_name}",flush=True)

                new_file_name =os.path.join(self.clip_dir,self.clip_prefix + champ_name + "vs" + enemy_name + "_" + datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + ".mp4")

                os.rename(self.movie_file_name, new_file_name)

                # 前回のファイル名を更新
                self.movie_file_name_prev=self.movie_file_name

                # クリップリストに追加
                self.clip_list.append(new_file_name)

                # クリップ状態をリセット
                self.clip_state = False

                # クリップ再生
                if play_immediately:
                    self._play_clip(obsadpt, new_file_name)

        if (play_immediately and self.replay_started_at is not None
                and time.monotonic() - self.replay_started_at >= 1):
            try:
                state = self._media_state(obsadpt)
            except RuntimeError:
                self._hide_replay(obsadpt)
                raise
            if state not in (
                    "OBS_MEDIA_STATE_PLAYING", "OBS_MEDIA_STATE_OPENING",
                    "OBS_MEDIA_STATE_BUFFERING"):
                self._hide_replay(obsadpt)

                        
    async def onEnd(self,obsadpt, lolapi,current_game_state,current_player_data):
        try:
            await self._finish_end(obsadpt, lolapi, current_game_state, current_player_data)
        except asyncio.CancelledError:
            if self.replay_started_at is not None:
                self._hide_replay(obsadpt)
            self.clip_list = []
            print("リプレイ終了処理を中断しました。残りのファイルは削除しません。", flush=True)
            raise

    async def _finish_end(self,obsadpt, lolapi,current_game_state,current_player_data):
        if self.clip_task is not None:
            try:
                await self.clip_task
            except asyncio.CancelledError:
                pass
        await self.onLoop(obsadpt, lolapi, current_game_state, current_player_data, False)
        for _ in range(10):
            if not self.clip_state:
                break
            await asyncio.sleep(1)
            await self.onLoop(obsadpt, lolapi, current_game_state, current_player_data, False)
        if self.clip_state:
            print("リプレイの保存先を確認できませんでした。ファイルは削除されません。", flush=True)
            self.clip_state = False

        try:
            if self.replay_at_game_end:
                await self.play_clips_by_duration(obsadpt, self.clip_list, 15)
        finally:
            self._hide_replay(obsadpt)

        if self.delete_replays and self.clip_list:
            obsadpt.SetInputSettings(self.clip_id_name, {"local_file": ""})
            for clip in self.clip_list:
                try:
                    os.remove(clip)
                except OSError as exc:
                    print(f"リプレイの削除に失敗しました: {clip}: {exc}", flush=True)
        self.clip_list = []

    async def onClose(self,obsadpt, lolapi,current_game_state,current_player_data):
        try:
            return await self.onEnd(obsadpt, lolapi,current_game_state,current_player_data)
        finally:
            obsadpt.StopReplayBuffer()


    async def play_clips_by_duration(self,obsadpt, clip_list: list[str], replay_seconds: int):
            for clip in clip_list:
                print(f"再生開始: {clip}")

                # クリップ再生
                self._play_clip(obsadpt, clip)
                play_flag = True
                await asyncio.sleep(1)

                # クリップ再生中はループして状態を監視
                while play_flag:
                    # 再生状態を取得
                    # 再生状態を確認
                    if self._media_state(obsadpt) not in (
                            "OBS_MEDIA_STATE_PLAYING", "OBS_MEDIA_STATE_OPENING",
                            "OBS_MEDIA_STATE_BUFFERING"):
                        play_flag = False
                    
                    # 1秒ごとに状態を確認
                    if play_flag:
                        await asyncio.sleep(1)

            print("全クリップ再生完了！")