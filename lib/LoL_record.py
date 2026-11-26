import os
import datetime
from pathlib import Path

from oauth2client.service_account import ServiceAccountCredentials
from googleapiclient.discovery import build

class LoLRecordManager:
    def __init__(self):
        print("録画マネージャー初期化",flush=True)

        return

    async def onSetup(self):
        add_settings = {
            ('LoL_record', 'file_dir', str(Path.home() / 'Videos')),
            ('LoL_record', 'file_prefix', 'LoL_'),
        }
        return add_settings
    
    async def initialize(self,obsadpt,settings):
        self.file_dir = settings['file_dir']
        self.file_prefix = settings['file_prefix']
        self.player_name     = settings['player_name']
        return

    async def onStart(self,obsadpt, lolapi,current_game_state,current_player_data):
        # OBS録画状態の取得
        record_status = obsadpt.GetRecordStatus()

        if record_status["responseData"]['outputActive']:
            print("録画は既に開始しています。",flush=True)
        else:
            try:
                obsadpt.StartRecord()
                print("録画を開始しました。",flush=True)
            except Exception as e:
                print(f"録画の開始に失敗しました: {e}",flush=True)
                        
    async def onEnd(self,obsadpt, lolapi,current_game_state,current_player_data):
        # OBS録画状態の取得
        record_status = obsadpt.GetRecordStatus()

        if record_status["responseData"]['outputActive']:
            try:
                filename = obsadpt.StopRecord()
                print("録画を終了しました。",flush=True)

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

                new_file_name =os.path.join(self.file_dir,self.file_prefix + champ_name + "vs" + enemy_name + "_" + datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + ".mp4")
                print(new_file_name)
                os.rename(filename, new_file_name)

            except Exception as e:
                print(f"録画の終了に失敗しました: {e}",flush=True)
        else:
            print("録画は既に終了しています。",flush=True)

    async def onClose(self,obsadpt, lolapi,current_game_state,current_player_data):
        return await self.onEnd(obsadpt, lolapi,current_game_state,current_player_data)

