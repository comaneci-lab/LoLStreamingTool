class LoLMapOverlayManager:
    def __init__(self):
        print("MapOverlayマネージャー初期化",flush=True)
        self.item_id = None
        self.player_list = []

        return

    async def onSetup(self):
        add_settings = {
            ('LoL_MAP_Overlay', 'snece_name', 'LoL_game'),
            ('LoL_MAP_Overlay', 'source_name', 'MAP完全隠し'),
        }
        return add_settings
    
    async def initialize(self,obsadpt,settings):
        self.snece_name     = settings['snece_name']
        self.source_name    = settings['source_name']
        self.player_list = []
        return

    async def onStart(self,obsadpt, lolapi,current_game_state,current_player_data):

        overlay_flag = False

        self.item_id = obsadpt.GetObsItemId(self.snece_name,self.source_name)

        print(f"item_id: {self.item_id}",flush=True)

        self.player_name = lolapi.player_summonerName
        # 自身のプレイヤーデータを取得
        champ_data = lolapi.GetPlyerByName(self.player_name)

        # チーム取得
        if champ_data:
            team = champ_data["team"]
        else:
            print('プレイヤー情報が取得できません。サモナーネームを確認してください。',flush=True)
            team = None

        # チームが取得チェック
        if team == "" or team is None or team == "NONE":
            # チーム特定不可としてTOPに仮置き
            print("チーム特定不可能のためSKIP。",flush=True)
            return

        print(f"チーム:{team}",flush=True)

        all_players=lolapi.GetAllPlayers()

        enemyteam_data  = [p for p in all_players if p["team"] != team]
        allyteam_data   = [p for p in all_players if p["team"] == team]

        for player in enemyteam_data:
            riotid = player.get('riotId')
            if riotid in self.player_list:
                # すでにある場合、obalay_falgをたてる
                overlay_flag = True
                pass
        
        if overlay_flag:
            obsadpt.SetSceneItemEnabled(self.snece_name, self.item_id, True)

        for player in allyteam_data:
            riotid = player.get('riotId')
            if riotid in self.player_list:
                # すでにある場合、obalay_falgをたてる
                pass
            else:
                self.player_list.append(riotid)            

    async def onEnd(self,obsadpt, lolapi,current_game_state,current_player_data):
        if self.item_id is not None:
            obsadpt.SetSceneItemEnabled(self.snece_name, self.item_id, False)

    async def onClose(self,obsadpt, lolapi,current_game_state,current_player_data):
        if self.item_id is not None:
            obsadpt.SetSceneItemEnabled(self.snece_name, self.item_id, False)
