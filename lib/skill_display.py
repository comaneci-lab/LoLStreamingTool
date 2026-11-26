import math
import copy

class SkillDisplayManager:
    def __init__(self):
        print("スキル表示マネージャー初期化",flush=True)
        self.scene = 'LoL_game'

        self.level_per_ad = 3.3
        self.base_ad = 66
        self.previous = None

        self.current_skill_damage = {
            'P': 0.0,
            'Q': 0,
            'W': 0,
            'E': 0,
            'R': 0.0
        }

        self.previous_skill_damage = {
            'P': 0.0,
            'Q': 0,
            'W': 0,
            'E': 0,
            'R': 0.0
        }
    
    async def initialize(self,obsadpt,settings):
        print("スキル表示初期化",flush=True)
        self.P_item_id           = obsadpt.GetObsItemId(self.scene,'passive')
        self.Q_item_id           = obsadpt.GetObsItemId(self.scene,'Q')
        self.W_item_id           = obsadpt.GetObsItemId(self.scene,'W')
        self.E_item_id           = obsadpt.GetObsItemId(self.scene,'E')
        self.R_item_id           = obsadpt.GetObsItemId(self.scene,'R')
        self.item_ids = {
            'P': self.P_item_id,
            'Q': self.Q_item_id,
            'W': self.W_item_id,
            'E': self.E_item_id,
            'R': self.R_item_id
        }

    async def onStart(self,obsadpt, lolapi,current_game_state,current_player_data):
        pass

    async def onLoop(self,obsadpt, lolapi,current_game_state,current_player_data):

        if self.previous is None:
            self.previous = copy.deepcopy(current_player_data)

        active_data = lolapi.GetActivePlayer()
        champ_data = lolapi.GetPlyerByName(active_data['summonerName'])
        current_player_data.updata(active_data,champ_data)

        add_damage = current_player_data.AD - (self.level_per_ad * (current_player_data.level - 1)) - self.base_ad + 5

        # Passive
        self.current_skill_damage['P'] = math.ceil(30 + (add_damage * 10 * 0.04)) / 10
        if self.current_skill_damage['P'] != self.previous_skill_damage['P']:
            if self.previous_skill_damage['P'] == 0.0:
                obsadpt.SetSceneItemEnabled(self.scene, self.item_ids['P'], True)
            obsadpt.SetInputSettings('passive', {"text": f"P:{self.current_skill_damage['P']}%"})

        # Q
        if current_player_data.q_level >= 1:
            if self.previous_skill_damage['Q'] == 0:
                obsadpt.SetSceneItemEnabled(self.scene, self.item_ids['Q'], True)
            self.current_skill_damage['Q'] = math.ceil((70 + ((current_player_data.q_level - 1) * 10)) + (add_damage * (90 + ((current_player_data.q_level - 1) * 5)) / 100))
            if self.current_skill_damage['Q'] != self.previous_skill_damage['Q']:
                obsadpt.SetInputSettings('Q', {"text": f"Q:{self.current_skill_damage['Q']}dm"})

        # W
        if current_player_data.w_level >= 1:
            if self.previous_skill_damage['W'] == 0:
                obsadpt.SetSceneItemEnabled(self.scene, self.item_ids['W'], True)
            self.current_skill_damage['W'] = math.ceil((110 + ((current_player_data.w_level - 1) * 40)) + current_player_data.AP)
            if self.current_skill_damage['W'] != self.previous_skill_damage['W']:
                obsadpt.SetInputSettings('W', {"text": f"W:{self.current_skill_damage['W']}dm"})

        # E
        if current_player_data.e_level >= 1:
            if self.previous_skill_damage['E'] == 0:
                obsadpt.SetSceneItemEnabled(self.scene, self.item_ids['E'], True)
            self.current_skill_damage['E'] = math.ceil((current_player_data.AD * (160 + (10 * (current_player_data.e_level - 1)))) / 100)
            if self.current_skill_damage['E'] != self.previous_skill_damage['E']:
                obsadpt.SetInputSettings('E', {"text": f"E:{self.current_skill_damage['E']}dm"})

        # R
        if current_player_data.r_level >= 1:
            if self.previous_skill_damage['R'] == 0:
                obsadpt.SetSceneItemEnabled(self.scene, self.item_ids['R'], True)
            self.current_skill_damage['R'] = math.ceil((30 + (add_damage * 10) * 0.04) * 4) / 10
            if self.current_skill_damage['R'] != self.previous_skill_damage['R']:
                obsadpt.SetInputSettings('R', {"text": f"R:{self.current_skill_damage['R']}%"})
        
        self.previous = copy.deepcopy(current_player_data)

    async def onEnd(self,obsadpt, lolapi,current_game_state,current_player_data):
        print("skilldisplay終了",flush=True)
        obsadpt.SetSceneItemEnabled(self.scene,self.item_ids['P'],False)
        obsadpt.SetSceneItemEnabled(self.scene,self.item_ids['Q'],False)
        obsadpt.SetSceneItemEnabled(self.scene,self.item_ids['W'],False)
        obsadpt.SetSceneItemEnabled(self.scene,self.item_ids['E'],False)
        obsadpt.SetSceneItemEnabled(self.scene,self.item_ids['R'],False)

    async def onClose(self,obsadpt, lolapi,current_game_state,current_player_data):
        return await self.onEnd(obsadpt, lolapi,current_game_state,current_player_data)

    async def onKill(self,obsadpt, lolapi,current_game_state,current_player_data):
        pass
    async def onDeath(self,obsadpt, lolapi,current_game_state,current_player_data):
        pass
