import os
import datetime
import asyncio
import time
from pathlib import Path

from oauth2client.service_account import ServiceAccountCredentials
from googleapiclient.discovery import build

class LoLClipManager:
    def __init__(self):
        print("クリップマネージャー初期化",flush=True)
        self.clip_task = None  # 非同期タスクの初期化
        self.clip_list = []

        return

    async def onSetup(self):
        add_settings = {
            ('LoL_clip', 'clip_delay', '3.0'),
            ('LoL_clip', 'clip_id_name', 'clip'),
            ('LoL_clip', 'clip_dir', str(Path.home() / 'Videos')),
            ('LoL_clip', 'clip_prefix', 'clip_'),
        }
        return add_settings
    
    async def initialize(self,obsadpt,settings):
        self.clip_delay     = float(settings['clip_delay'])
        self.clip_id_name   = settings['clip_id_name']
        self.clip_dir      = settings['clip_dir']
        self.clip_prefix    = settings['clip_prefix']
        self.game_scene_name = settings['game_scene_name']

        self.clip_item_id  = obsadpt.GetObsItemId(self.game_scene_name,self.clip_id_name)

        self.clip_state = False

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
        self.clip_task = asyncio.create_task(obsadpt.DelayedSave(self.clip_delay))  # 3秒後に非同期で実行                  

    async def onDeath(self,obsadpt,lolapi,current_game_state,current_player_data):
        self.clip_task = asyncio.create_task(obsadpt.DelayedSave(self.clip_delay))  # 3秒後に非同期で実行                  

    async def onLoop(self,obsadpt,lolapi,current_game_state,current_player_data):
        # タスクの状態を監視
        if self.clip_task is not None:
            self.clip_state = await self.clip_task

        # クリップの存在確認
        if self.clip_state:
            #BufferReplayのファイル名取得
            self.movie_file_name = obsadpt.GetReplayFileName()
                                
            # リプレイ再生確認
            # リプレイ保存からファイル名反映までのタイムラグがあるため、反映完了を監視
            if(self.movie_file_name!=self.movie_file_name_prev):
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

                # クリップ再生
                obsadpt.ClipReplay(self.game_scene_name,self.clip_item_id,new_file_name)

                # 前回のファイル名を更新
                self.movie_file_name_prev=self.movie_file_name

                # クリップリストに追加
                self.clip_list.append(new_file_name)

                # クリップ状態をリセット
                self.clip_state = False
            else:
                self.clip_state = False                            

                        
    async def onEnd(self,obsadpt, lolapi,current_game_state,current_player_data):
        # クリップリストの再生
        await self.play_clips_by_duration(obsadpt,self.clip_list,15)

        # クリップ再生を停止
        obsadpt.SetSceneItemEnabled(self.game_scene_name,self.clip_item_id,False)

        # クリップリストをリセット
        self.clip_list = []

    async def onClose(self,obsadpt, lolapi,current_game_state,current_player_data):
        obsadpt.StopReplayBuffer()
        return await self.onEnd(obsadpt, lolapi,current_game_state,current_player_data)


    async def play_clips_by_duration(self,obsadpt, clip_list: list[str], replay_seconds: int):
            for clip in clip_list:
                print(f"再生開始: {clip}")

                # クリップ再生
                obsadpt.ClipReplay(self.game_scene_name,self.clip_item_id,clip)
                play_flag = True
                time.sleep(1)

                # クリップ再生中はループして状態を監視
                while play_flag:
                    # 再生状態を取得
                    res = obsadpt.ws.base_client.req(
                            "GetMediaInputStatus",
                            {
                                "inputName": self.clip_id_name,    # ソース名を指定
                            }
                        )
                    # 再生状態を確認
                    if res.get("responseData", {}).get("mediaState") != "OBS_MEDIA_STATE_PLAYING":
                        play_flag = False
                    
                    # 1秒ごとに状態を確認
                    time.sleep(1)

            print("全クリップ再生完了！")