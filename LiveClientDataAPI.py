import requests
import logging

class LiveClientDataAPI:
    def __init__(self, api_url):
        self.api_url = api_url
        self.api_data = None
        self.api_data_prev = None
        self.api_date_prev = None
        self.player_summonerName = None
        self.player_name = None
        self.player_team = None
        self.enemy_name = None
        self.ally_players = None
        self.enemy_pleyers = None
        self.eventID = -1
    
    def reset(self):
        self.api_data = None
        self.api_date_prev = None
        self.api_data_prev = None
        self.player_summonerName = None
        self.player_name = None
        self.player_team = None
        self.player_position = None
        self.enemy_name = None
        self.ally_players = None
        self.enemy_pleyers = None
        self.eventID = -1

    def GetApiData(self):
        """API からデータを取得"""
        try:
            response = requests.get(self.api_url, verify=False, timeout=5)
            if response.status_code == 200:
                self.api_data_prev = self.api_data
                self.api_data = response.json()
                return self.api_data
            else:
                return None
        except requests.exceptions.RequestException:
            return None
    
    def GetGameDate(self):
        """API からゲーム日時を取得"""
        if self.api_data is not None:
            return self.api_data.get("gameData", {}).get("gameTime", 0)
        else:
            return 9999  # APIデータがない場合は大きな値を返す 
        
    def GetActivePlayer(self):
        """API からアクティブプレイヤーデータを取得"""
        if self.api_data and 'activePlayer' in self.api_data:
            return self.api_data['activePlayer']
        return None
    
    def GetAllPlayers(self):
        """API から全プレイヤーデータを取得"""
        if self.api_data and 'allPlayers' in self.api_data:
            return self.api_data['allPlayers']
        return None
    
    def GetPlyerByName(self,summonerName):
        """指定した名前のプレイヤーデータを取得"""
        all_players = self.GetAllPlayers()
        if all_players:
            for player in all_players:
                if player.get('riotId') == summonerName:
                    return player
        return None

    def GetPlyerBriotIdGameName(self, player_name):
        """指定した名前のプレイヤーデータを取得"""
        all_players = self.GetAllPlayers()
        if all_players:
            for player in all_players:
                if player.get('riotIdGameName') == player_name:
                    return player
                if player.get('summonerName') == player_name:
                    return player                    
        return None

    def GetEvents(self):
        """API からイベントデータを取得"""
        if self.api_data and 'events' in self.api_data:
            return self.api_data['events']['Events']
        return None
    
    def GetGameData(self):
        """API からゲームデータを取得"""
        if self.api_data and 'gameData' in self.api_data:
            return self.api_data['gameData']
        return None
    def GetGameMode(self):
        """API からゲームモードを取得"""
        game_data = self.GetGameData()
        if game_data and 'gameMode' in game_data:
            return game_data['gameMode']
        return None
    
    #　ゲーム情報をロード
    def LoadGameInfo(self):
        active_data = self.GetActivePlayer()
        all_players = self.GetAllPlayers()
        player = None

        try:
            if 'riotId' in active_data:
                self.player_summonerName    = active_data['riotId']
                self.player_name            = active_data['riotIdGameName']
                player = self.GetPlyerByName(self.player_summonerName)
                self.player_team            = player['team']
                self.player_position        = player['position']
            else:
                # activedataが取れない時の仮置き
                self.player_team          = 'ORDER'
                self.player_position      = 'TOP'

        except Exception as e:
            logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
            print(f"LoadGameInfoに失敗しました: {e}",flush=True)
            print(f"active_data{active_data}",flush=True)


        if all_players and self.player_summonerName:
            if player:
                self.enemy_name     = [p['riotIdGameName'] for p in all_players if p['team'] != self.player_team and p['position'] == self.player_position ]
            self.ally_players   = [p['riotIdGameName'] for p in all_players if p['team'] == self.player_team]
            self.enemy_pleyers  = [p['riotIdGameName'] for p in all_players if p['team'] != self.player_team]
    
    def GetPlayerScore(self,riotId):
        all_players = self.GetAllPlayers()
        if all_players:
            for player in all_players:
                if player.get('riotId') == riotId:
                    return player.get('scores', {})
        return {}

    def CheckNewEvent(self):
        events = self.GetEvents()
        new_events = []
        event_id   = -1
        if events:
            for i, event in enumerate(events):
                try:
                    event_id = event['EventID']
                    if event_id > self.eventID:
                        self.eventID = event_id
                        new_events.append(event)
                except Exception as e:
                    logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
                    print(f"イベント処理中にエラー発生: {e}", flush=True)
        return new_events
    

    def CheckNewEventByID(self,eventID):
        events = self.GetEvents()
        new_events = []
        current_eventID   = eventID
        if events:
            for i, event in enumerate(events):
                try:
                    event_id = event['EventID']
                    if event_id > eventID:
                        current_eventID = event_id
                        new_events.append(event)
                except Exception as e:
                    logging.error("エラーが発生しました", exc_info=True)  # exc_info=Trueでトレースバックも記録
                    print(f"イベント処理中にエラー発生: {e}", flush=True)
        return new_events, current_eventID
        
    def GetAllyPlayers(self):
        return self.ally_players