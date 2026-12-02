import os
import datetime
import json
from pathlib import Path

from oauth2client.service_account import ServiceAccountCredentials
from googleapiclient.discovery import build

class LoLJsonManager:
    def __init__(self):
        print("Jsonマネージャー初期化",flush=True)

        return

    async def onSetup(self):
        add_settings = {
            ('LoL_json', 'file_dir', str(Path.home() / 'Videos')),
        }
        return add_settings
    
    async def initialize(self,obsadpt,settings):
        self.file_dir = settings['file_dir']
        return

    async def onStart(self,obsadpt, lolapi,current_game_state,current_player_data):
        # 自身のプレイヤーデータを取得
        self.player_name = lolapi.player_name
        champ_data = lolapi.GetPlyerByName(lolapi.player_summonerName) if lolapi.player_summonerName else None

        # レーン取得
        if champ_data:
            position = champ_data["position"]
        else:
            print('プレイヤー情報が取得できません。サモナーネームを確認してください。',flush=True)
            position = None

        # レーンが取得チェック
        if position == "" or position is None or position == "NONE":
            position = "TOP"
            # レーン特定不可としてTOPに仮置き
            print("レーン特定不可能のためTOPに仮置き。",flush=True)

        print(f"レーン:{position}",flush=True)

        all_players = lolapi.GetAllPlayers() or []

        taimen_data = [
            p for p in all_players
            if p.get("position") == position
            and p.get("riotId") != lolapi.player_summonerName
        ]

        self.yourself_champion = champ_data['championName'] if champ_data else "Unknown"
        self.opponent_champion = taimen_data[0]['championName'] if taimen_data else "Unknown"

        filewrite(self,lolapi.api_data,"game_start")


    async def onEnd(self,obsadpt, lolapi,current_game_state,current_player_data):
        snapshot = lolapi.api_data if lolapi.api_data is not None else lolapi.api_data_prev
        filewrite(self, snapshot, "game_end")

    async def onClose(self,obsadpt, lolapi,current_game_state,current_player_data):
        return await self.onEnd(obsadpt, lolapi,current_game_state,current_player_data)

def filewrite(self,json_info,trigger):
    # Jsonファイル出力処理
    try:
        output_file = os.path.join(self.file_dir, "LoL_" + self.yourself_champion + "vs"+ self.opponent_champion + "_" + trigger + "_" + datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + ".json")
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(json_info, f, ensure_ascii=False, indent=4)

        print(f"試合データをファイルに出力しました。{output_file}", flush=True)
    except Exception as e:
        print(f"ファイル名の変更に失敗しました: {e}", flush=True)   


    return
