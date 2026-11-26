import asyncio
import sys
from pathlib import Path

import pandas as pd
import gspread
from oauth2client.service_account import ServiceAccountCredentials
from googleapiclient.discovery import build

class HtcDisplayManager:
    def __init__(self):
        print("HTC表示マネージャー初期化",flush=True)
        # 固定値
        self.game_scene_name = 'LoL_game'
        self.HTC_id_name = 'HTC_GAS'
        self.start_delay = 10
        self.display_time = 20
       
        return

    async def onSetup(self):
        add_settings = {
            ('htc_display', 'game_scene_name', 'LoL_game'),
            ('htc_display', 'HTC_id_name', 'HTC_GAS'),
            ('htc_display', 'start_delay', '10'),
            ('htc_display', 'display_time', '20'),
        }
        return add_settings

    async def initialize(self,obsadpt,settings):
        print("HTCのアイテムIDを取得",flush=True)
        self.HTC_item_id   = obsadpt.GetObsItemId(self.game_scene_name,self.HTC_id_name)
        self.game_scene_name = settings['game_scene_name']
        self.HTC_id_name = settings['HTC_id_name']
        self.start_delay = int(settings['start_delay'])
        self.display_time = int(settings['display_time'])

        return

    async def onStart(self,obsadpt, lolapi,current_game_state,current_player_data):
        try:
            # プラクティスモードかチェック
            if (lolapi.GetGameMode() == "PRACTICETOOL"):
                # プラクティスモードの場合、HTC表示は無効
                # プラクティスモードだと自身のレーン情報がNONEとなるため
                print("プラクティスモードのため、HTC表示は無効化されます。",flush=True)

            else:

                active_player = lolapi.GetActivePlayer()
                player_name = lolapi.player_summonerName

                champ_data = lolapi.GetPlyerByName(player_name)
                print(f"チャンプ名：{champ_data['championName']}, ポジション：{champ_data['position']}",flush=True)

                players = lolapi.GetAllPlayers()
                taimen_data = next(p for p in players if p["position"] == champ_data['position'] and p['riotId'] != champ_data['riotId'])
                
                if taimen_data:
                    print("HTC表示",flush=True)

                    # 対面のPlayerデータをフィルタ
                    print(f"対面：{taimen_data['championName']}")
                    filter_spreadsheet(taimen_data['championName'])

                    # 試合開始から表示までのディレイ
                    await asyncio.sleep(self.start_delay)

                    # HTC表示
                    obsadpt.SetSceneItemEnabled(self.game_scene_name,self.HTC_item_id,True)

                    await asyncio.sleep(self.display_time)

                    obsadpt.SetSceneItemEnabled(self.game_scene_name,self.HTC_item_id,False)
        except Exception as e:
            print(f"HTC表示に失敗しました: {e}",flush=True)
                        
    async def onEnd(self,obsadpt, lolapi,current_game_state,current_player_data):
        print("HTCdisplay終了",flush=True)
        obsadpt.SetSceneItemEnabled(self.game_scene_name,self.HTC_item_id,False)

    async def onClose(self,obsadpt, lolapi,current_game_state,current_player_data):
        return await self.onEnd(obsadpt, lolapi,current_game_state,current_player_data)


def get_base_path():
    if getattr(sys, 'frozen', False):
        return Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def filter_spreadsheet(not_value):
    base_path = get_base_path()
    json_path = base_path / "key" / "service_account.json"
    spreadsheet_key = (base_path / "key" / "htc_spreadsheet_id.txt").read_text(encoding="utf-8").strip()
    sheet_name = 'HTC'
    column_index = 0  # A列

    scope = [
        'https://spreadsheets.google.com/feeds',
        'https://www.googleapis.com/auth/drive',
        'https://www.googleapis.com/auth/spreadsheets'
    ]
    credentials = ServiceAccountCredentials.from_json_keyfile_name(json_path, scope)
    client = gspread.authorize(credentials)
    spreadsheet = client.open_by_key(spreadsheet_key)
    worksheet = spreadsheet.worksheet(sheet_name)

    data = pd.DataFrame(worksheet.get_all_values())

    sheet_id = worksheet._properties['sheetId']
    service = build('sheets', 'v4', credentials=credentials)

    # フィルター解除
    request_body = {
        "requests": [
            {
                "clearBasicFilter": {
                    "sheetId": sheet_id
                }
            }
        ]
    }

    service.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet.id,
        body=request_body
    ).execute()
    print("既存のフィルタを解除しました")

    #　フィルター適用
    request_body = {
        "requests": [
            {
                "setBasicFilter": {
                    "filter": {
                        "range": {
                            "sheetId": sheet_id,
                            "startRowIndex": 0,
                            "startColumnIndex": 0,
                            "endColumnIndex": len(data.columns)
                        },
                        "criteria": {
                            str(column_index): {
                                "condition": {
                                    "type": "TEXT_EQ",
                                    "values": [{"userEnteredValue": not_value}]
                                }
                            }
                        }
                    }
                }
            }
        ]
    }

    service.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet.id,
        body=request_body
    ).execute()

    print(f"フィルターを適用しました（列{column_index} = '{not_value}'）")