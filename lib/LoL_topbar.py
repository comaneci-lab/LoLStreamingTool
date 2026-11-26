import math
import copy
import csv

import asyncio
import time
import requests
import json
import os
import sys
from pathlib import Path
import pathlib

# ...（LoLRecordの関数やクラス定義は省略）...

def get_base_path():
    # PyInstaller の onefile 実行時は _MEIPASS に展開される
    if getattr(sys, 'frozen', False):
        # _MEIPASS が存在すればそれを使い、なければ実行ファイルの親を使う
        return Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent))
    else:
        # スクリプト実行時はプロジェクトルートを返す（lib の親を想定）
        return Path(__file__).resolve().parent.parent

base_dir = get_base_path()

# Path オブジェクトで obs フォルダを構築（存在チェックしやすい）
image_folder = base_dir / "obs"
print(f"LoL_topbar image_folder={image_folder}", flush=True)

scene_name ='LoL_game'
item_id_prefix = 'LOLSTM_TOPBAR'

ORDER_COLOR = 16763961
CHAOS_COLOR = 4473855



class LoLTopBarManager:
    def __init__(self):
        print("表示マネージャー初期化",flush=True)
        self.scene = 'LoL_game'

        self.item_map = load_item_map(f"{base_dir}/env/item_list.csv")

        self.TOP_ITEM_DEL = 'n'

        self.total_price = {
            "ORDER":0.0,
            "CHAOS":0.0
        }

        self.team_color = {
            "ORDER": ORDER_COLOR,
            "CHAOS": CHAOS_COLOR
        }

        self.ally_color = ORDER_COLOR
        self.enemy_color = CHAOS_COLOR

        self.prev_structured_data = None

    async def onSetup(self):
        add_settings = {
            ('LoL_topbar', 'TOP_ITEM_DEL', 'n'),
        }
        return add_settings

    async def initialize(self,obsadpt,settings):
        self.TOP_ITEM_DEL = settings['TOP_ITEM_DEL']
        return

    async def onStart(self,obsadpt, lolapi,current_game_state,current_player_data):

        # plyaerのチームを取得
        active_player=lolapi.GetActivePlayer()


        if not current_game_state.spectate_mode:
            player_data=lolapi.GetPlyerByName(active_player['riotId'])
            current_team = player_data['team']
        else:
            current_team = "ORDER"
            
        if current_team == "ORDER":
            self.team_color = {
                "ORDER": ORDER_COLOR,
                "CHAOS": CHAOS_COLOR
            }
        else:
            self.team_color = {
                "ORDER": CHAOS_COLOR,
                "CHAOS": ORDER_COLOR
            }


        #初期作成
        create_dragon_sceneitems(obsadpt, scene_name, image_folder)
        create_topbar_sceneitems(obsadpt, scene_name, image_folder)
        # create_feats_sceneitems(obsadpt, scene_name, image_folder)

        # 実行部分
        players_data = lolapi.GetAllPlayers()
        structured_data = build_player_data(players_data, self.item_map)
        update_dragons(obsadpt,scene_name,current_game_state,image_folder)
        update_topbar(self,obsadpt,scene_name,current_game_state)
        # update_feats(obsadpt,scene_name,current_game_state)
        self.prev_structured_data = structured_data


        # item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_FEATS")
        # obsadpt.SetSceneItemEnabled(scene_name,item_id,True)

        item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_DRAGONS")
        obsadpt.SetSceneItemEnabled(scene_name,item_id,True)

        item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_FRAME")
        obsadpt.SetSceneItemEnabled(scene_name,item_id,True)

        pass

    async def onLoop(self,obsadpt, lolapi,current_game_state,current_player_data):

        # 実行部分
        players_data = lolapi.GetAllPlayers()
        structured_data = build_player_data(players_data, self.item_map)

        #更新がなかったらスキップ
        if(has_player_data_changed(structured_data,self.prev_structured_data)):
            # チームごとの合計金額を計算
            self.total_price['ORDER'] = round(calculate_team_total_price(structured_data,"ORDER")/1000,1)
            self.total_price['CHAOS'] = round(calculate_team_total_price(structured_data,"CHAOS")/1000,1)

            # update_feats(obsadpt,scene_name,current_game_state)
            update_dragons(obsadpt,scene_name,current_game_state,image_folder)
            update_topbar(self,obsadpt,scene_name,current_game_state)

        self.prev_structured_data = structured_data
        pass

    async def onEnd(self,obsadpt, lolapi,current_game_state,current_player_data):
        print("LoLTopBarrdisplay終了",flush=True)

        # プレイヤーデータ非表示
        positions = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]

        # # 偉業非表示
        # feats = {
        #     "feat_of_tower":"TOWER",
        #     "feat_of_kill":"BLOOD",
        #     "feat_of_monster":"MONSTER",
        #     "feat_of_strength":"FEAT_OF_POWER"

        # }
        # for feat in ['feat_of_tower','feat_of_kill','feat_of_monster','feat_of_strength']:
        #     for team_side in ["ORDER", "CHAOS"]:
        #         item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_{team_side}_{feats[feat]}")
        #         obsadpt.SetSceneItemEnabled(scene_name,item_id,False)
        
        # item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_FEATS")
        # obsadpt.SetSceneItemEnabled(scene_name,item_id,False)

        # ドラゴン非表示
        for team in ["ORDER", "CHAOS"]:
            for i in range(1,5):
                item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_{team}_dragon_{i}")
                obsadpt.SetSceneItemEnabled(scene_name,item_id,False)
                
        item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_DORAGON_FEAT")
        obsadpt.SetSceneItemEnabled(scene_name,item_id,False)

        item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_DRAGONS")
        obsadpt.SetSceneItemEnabled(scene_name,item_id,False)

        # TOPBAR初期化
        team = {"ORDER","CHAOS"}
        top_data = ["AtakhanKill","DragonKill","BaronKill","HordeKill","TurretKilled","ChampionKill"]

        # TOPBAR初期化
        for t in team:
            for td in top_data:
                item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_{t}_{td}")
                obsadpt.SetInputSettings(f"{item_id_prefix}_{t}_{td}",{"text":f"0"})
                obsadpt.SetSceneItemEnabled(scene_name,item_id,False)
            obsadpt.SetInputSettings(f"{item_id_prefix}_{t}_Gold",{"text":f"0.0K"})
            item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_{t}_Gold")
            obsadpt.SetSceneItemEnabled(scene_name,item_id,False)

        item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_FRAME")
        obsadpt.SetSceneItemEnabled(scene_name,item_id,False)


    async def onClose(self,obsadpt, lolapi,current_game_state,current_player_data):
        await self.onEnd(obsadpt, lolapi,current_game_state,current_player_data)

        if self.TOP_ITEM_DEL == 'y':
            print("LoLTopBar displayシーンアイテム削除開始",flush=True)
            obsadpt.DeleteSceneItemsByPrefix(scene_name,item_id_prefix)



# CSV読み込み: itemID -> {"name": ..., "total_gold": ...}
def load_item_map(filepath=None):

    if filepath is None:
        base_path = get_base_path()
        filepath = base_path / 'env' / 'item_list.csv'
            
    item_map = {}
    with open(filepath, newline='', encoding='utf-8') as csvfile:
        reader = csv.DictReader(csvfile)
        for row in reader:
            try:
                item_id = int(row["itemID"])
            except Exception:
                continue
            item_map[item_id] = {
                "name": row.get("name", row.get("displayName", "")),
                "total_gold": int(row.get("total_gold", row.get("price", 0) or 0))
            }
    return item_map

# プレイヤーごとの構造化データを構築
def build_player_data(players_data, item_map):
    # custmとかでロール選択できないときの暫定pos対応
    pre_position ={
        1:"TOP",
        2:"JUNGLE",
        3:"MIDDLE",
        4:"BOTTOM",
        5:"UTILITY"
    }
    order_count = 0
    chaos_count = 0

    player_dict = {}
    for player in players_data:
        riotid = player.get("summonerName", "Unknown")
        champ_name = player.get("championName", "Unknown")
        position = player.get("position", "")
        team = player.get("team", "Unknown")
        items_raw = player.get("items", [])
        level = player.get("level","")
        scores = player.get("scores",[])

        items = []
        total_price = 0

        if position == "" or position is None or position == "NONE":
            if team == "ORDER":
                position = pre_position.get(order_count,"")
            else:
                position = pre_position.get(chaos_count,"")

        for item in items_raw:
            item_id = item.get("itemID")
            meta = item_map.get(item_id, {})
            item_name = meta.get("name", item.get("displayName", "不明"))
            price = meta.get("total_gold", item.get("price", 0))
            count = item.get("count", 1)
            slot = item.get("slot", -1)
            total_price += price * count  # 合計に加算！
            
            items.append({
                "itemID": item_id,
                "itemName": item_name,
                "count": count,
                "slot": slot,
                "price": price
            })
            

        player_dict[riotid] = {
            "championName": champ_name,
            "position":     position,
            "team":         team,
            "items":        items,
            "total_price":  total_price,
            "level":        level,
            "scores":       scores
        }
        if team == "ORDER":
            order_count += 1
        else:
            chaos_count += 1
    return player_dict

def calculate_team_total_price(structured_data, team_name):
    total_price = 0
    for player_data in structured_data.values():
        if player_data.get("team") == team_name:
            for item in player_data.get("items", []):
                total_price += item.get("price", 0)
    return total_price

   
# def update_feats(obsadpt, scene_name, current_game_state):
#     feats = {
#         "feat_of_tower":"TOWER",
#         "feat_of_kill":"BLOOD",
#         "feat_of_monster":"MONSTER",
#         "feat_of_strength":"FEAT_OF_POWER"

#     }
#     for feat in ['feat_of_tower','feat_of_kill','feat_of_monster','feat_of_strength']:
#         for team_side in ["ORDER", "CHAOS"]:
#             if(current_game_state.team_stats[team_side][feat]):
#                 item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_{team_side}_{feats[feat]}")
#                 res = obsadpt.SetSceneItemEnabled(scene_name,item_id,True)
#     pass


def has_player_data_changed(structured_data,prev_structured_data):
    curr_json = json.dumps(structured_data,sort_keys=True)
    prev_json = json.dumps(prev_structured_data,sort_keys=True)
    return prev_json != curr_json

def create_dragon_sceneitems(obsadpt, scene_name, image_folder):

    # すべてのシーンアイテムを取得
    all_item_id = obsadpt.GetAllSceneItems(scene_name)
    
    created_id = None

    dragon_x = 866
    dragon_y = 95
    dragon_scale_X = 0.55
    dragon_scale_Y = 0.55

    # シーン名
    source_name = f"{item_id_prefix}_DRAGONS"
    # シーン種類
    source_kind = "image_source"
    # シーン設定
    source_image = f"{image_folder}/TOPBAR_DRAGONS.png"
    source_settings = {"file": source_image}

    
    # 作成済みかチェック
    created_id = obsadpt.GetObsItemId(scene_name,source_name)

    # なければ作る
    if created_id is None:
        # シーンアイテム作成
        obsadpt.CreateSceneItem(scene_name,source_name,source_kind,source_settings)

        # 作成したシーンアイテムIDを取得
        item_id = obsadpt.GetObsItemId(scene_name,source_name)

        # 位置とスケール設定
        positions = {
            "positionX": dragon_x,
            "positionY": dragon_y,
            "scaleX": dragon_scale_X,
            "scaleY": dragon_scale_Y,
            "rotation": 180.0
        }

        # 位置とスケールをOBSに設定
        obsadpt.SetSceneItemTransform(scene_name,item_id,positions)
    else:
        #print(f"{champ_source}は作成済み")
        created_id = None

    dragon_spacing = 30
    dragon_order_x = 520
    dragon_chaos_x = 730
    dragon_base_y = 60
    dragon_scale_X = 0.8
    dragon_scale_Y = 0.8

    ## dragon作成
    # 4体分ループ
    for i in range(4):
        for team_side in ["ORDER", "CHAOS"]:
            y = dragon_base_y

            # シーン名
            source_name = f"{item_id_prefix}_{team_side}_dragon_{i+1}"
            # シーン種類
            source_kind = "image_source"
            # シーン設定
            source_image = f"{image_folder}/dragon/empty.png"
            source_settings = {"file": source_image}

            
            # 作成済みかチェック
            created_id = obsadpt.GetObsItemId(scene_name,source_name)

            # なければ作る
            if created_id is None:
                # シーンアイテム作成
                obsadpt.CreateSceneItem(scene_name,source_name,source_kind,source_settings)

                # 作成したシーンアイテムIDを取得
                item_id = obsadpt.GetObsItemId(scene_name,source_name)

                # ORDERかCHAOSで位置決定
                if team_side == "ORDER":
                    x = dragon_order_x + (4 - i) * dragon_spacing
                else:
                    x = dragon_chaos_x + i       * dragon_spacing

                # 位置とスケール設定
                positions = {
                    "positionX": x,
                    "positionY": y,
                    "scaleX": dragon_scale_X - 0.1,
                    "scaleY": dragon_scale_Y - 0.1
                }

                # 位置とスケールをOBSに設定
                obsadpt.SetSceneItemTransform(scene_name,item_id,positions)
            else:
                #print(f"{champ_source}は作成済み")
                created_id = None

    ## ドラゴンフィート作成
    # シーン名
    source_name = f"{item_id_prefix}_DORAGON_FEAT"
    # シーン種類
    source_kind = "image_source"
    # シーン設定
    source_image = f"{image_folder}/dragon/empty.png"
    source_settings = {"file": source_image}

    
    # 作成済みかチェック
    created_id = obsadpt.GetObsItemId(scene_name,source_name)

    # なければ作る
    if created_id is None:
        # シーンアイテム作成
        obsadpt.CreateSceneItem(scene_name,source_name,source_kind,source_settings)

        # 作成したシーンアイテムIDを取得
        item_id = obsadpt.GetObsItemId(scene_name,source_name)

        # 位置決定
        x = dragon_order_x + 5 * dragon_spacing + 3
        y = dragon_base_y - 12


        # 位置とスケール設定
        positions = {
            "positionX": x,
            "positionY": y,
            "scaleX": dragon_scale_X - 0.1,
            "scaleY": dragon_scale_Y - 0.1

        }

        # 位置とスケールをOBSに設定
        obsadpt.SetSceneItemTransform(scene_name,item_id,positions)

    else:
        #print(f"{champ_source}は作成済み")
        created_id = None

    return

def update_dragons(obsadpt, scene_name, current_game_state,image_folder):
    for team in ["ORDER", "CHAOS"]:
        dragon_count = 0
        for dragon in current_game_state.team_stats[team]['Dragons']:
            dragon_type = current_game_state.team_stats[team]['Dragons'][dragon]
            source_image = f"{image_folder}/dragon/{dragon_type}.png"
            item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_{team}_dragon_{dragon}")

            if dragon_type.strip():
                res = obsadpt.SetInputSettings(f"{item_id_prefix}_{team}_dragon_{dragon}",{"file":f"{source_image}"})
                dragon_count += 1
                #print(res)
                obsadpt.SetSceneItemEnabled(scene_name,item_id,True)
            else:
                obsadpt.SetSceneItemEnabled(scene_name,item_id,False)
            
            if dragon_count >= 4:
                item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_DORAGON_FEAT")
                source_image = f"{image_folder}/dragon/{dragon_type}_feat.png"
                res = obsadpt.SetInputSettings(f"{item_id_prefix}_DORAGON_FEAT",{"file":f"{source_image}"})
                obsadpt.SetSceneItemEnabled(scene_name,item_id,True)
                
    return


def create_topbar_sceneitems(obsadpt, scene_name,image_folder):
    spacing = 61
    chaos_x = 1040
    order_x = 525
    base_y = 15
    scale_X = 1.0
    scale_Y = 1.0

    # すべてのシーンアイテムを取得
    spectate_item_id = obsadpt.GetAllSceneItems(scene_name)

    created_id = None

    team = {"ORDER","CHAOS"}
    top_data = ["AtakhanKill","DragonKill","BaronKill","HordeKill","TurretKilled","Gold","ChampionKill"]

    # TOPBAR初期化

    frame_x = 476
    frame_y = 1
    frame_scale_X = 1.0
    frame_scale_Y = 1.0

    # シーン名
    source_name = f"{item_id_prefix}_FRAME"
    # シーン種類
    source_kind = "image_source"
    # シーン設定
    source_image = f"{image_folder}/TOPBAR_FRAME.png"
    source_settings = {"file": source_image}

    
    # 作成済みかチェック
    created_id = obsadpt.GetObsItemId(scene_name,source_name)

    # なければ作る
    if created_id is None:
        # シーンアイテム作成
        obsadpt.CreateSceneItem(scene_name,source_name,source_kind,source_settings)

        # 作成したシーンアイテムIDを取得
        item_id = obsadpt.GetObsItemId(scene_name,source_name)

        # 位置とスケール設定
        positions = {
            "positionX": frame_x,
            "positionY": frame_y,
            "scaleX": frame_scale_X,
            "scaleY": frame_scale_Y
        }

        # 位置とスケールをOBSに設定
        obsadpt.SetSceneItemTransform(scene_name,item_id,positions)

    else:
        #print(f"{champ_source}は作成済み")
        created_id = None

    for t in team:
        i = 0
        for td in top_data:

            # シーン名
            source_name = f"{item_id_prefix}_{t}_{td}"
            # シーン種類
            source_kind = "text_gdiplus_v3"
            # シーン設定
            source_settings = {
                        "text": "0",
                        "color": ORDER_COLOR if t == "ORDER" else CHAOS_COLOR,
                        "font":{
                            "facd":"arial",
                            "size": 25
                        }
                    }

            # 作成済みかチェック
            created_id = obsadpt.GetObsItemId(scene_name,source_name)

            # なければ作る
            if created_id is None:
                obsadpt.CreateSceneItem(scene_name,source_name,source_kind,source_settings)

                # 作成したシーンアイテムIDを取得
                item_id = obsadpt.GetObsItemId(scene_name,source_name)

                if t == "ORDER":
                    if td == "ChampionKill":
                        x = order_x + i * spacing + 20
                    elif    td == "Gold":
                        x = order_x + i * spacing - 5  
                    else:
                        x = order_x + i * spacing
                else:
                    if td == "ChampionKill":
                        x = chaos_x + (6 - i)       * spacing - 30
                    elif td == "Gold":
                        x = chaos_x + (6 - i)       * spacing - 15
                    else:
                        x = chaos_x + (6 - i)       * spacing

                # 位置とスケール設定
                positions = {
                        "positionX": x,
                        "positionY": base_y,
                        "scaleX": scale_X,
                        "scaleY": scale_Y
                    }

                # 位置とスケールをOBSに設定
                obsadpt.SetSceneItemTransform(scene_name,item_id,positions)
            else:
                #print(f"{source_source}は作成済み")
                created_id = None

            i += 1


def update_topbar(self,obsadpt, scene_name, current_game_state):
    team = {"ORDER","CHAOS"}
    top_data = ["AtakhanKill","DragonKill","BaronKill","HordeKill","TurretKilled","ChampionKill"]

    # TOPBAR初期化
    for t in team:
        for td in top_data:
            item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_{t}_{td}")
            obsadpt.SetInputSettings(f"{item_id_prefix}_{t}_{td}",{"text":f"{current_game_state.team_stats[t][td]}","color":self.team_color[t]})
            obsadpt.SetSceneItemEnabled(scene_name,item_id,True)
        obsadpt.SetInputSettings(f"{item_id_prefix}_{t}_Gold",{"text":f"{self.total_price[t]}K","color":self.team_color[t]})
        item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_{t}_Gold")
        obsadpt.SetSceneItemEnabled(scene_name,item_id,True)

# def create_feats_sceneitems(obsadpt, scene_name, image_folder):
#     # ポジション順
#     feats = ["BLOOD", "MONSTER", "TOWER"]

#     feats_spacing = 25
#     feats_order_x = 1145
#     feats_chaos_x = feats_order_x + 125
#     feats_base_y = 60
#     feats_scale_x = 0.2
#     feats_scale_y = 0.2

#     # すべてのシーンアイテムを取得
#     all_item_id = obsadpt.GetAllSceneItems(scene_name)

#     created_id = None


#     feat_x = 1133
#     feat_y = 49
#     feat_scale_X = 0.6
#     feat_scale_Y = 0.6

#     ## 力の偉業作成
#     # シーン名
#     source_name = f"{item_id_prefix}_FEATS"
#     # シーン種類
#     source_kind = "image_source"
#     # シーン設定
#     source_image = f"{image_folder}/TOPBAR_FEATS.png"
#     source_settings = {"file": source_image}

    
#     # 作成済みかチェック
#     created_id = obsadpt.GetObsItemId(scene_name,source_name)

#     # なければ作る
#     if created_id is None:
#         # シーンアイテム作成
#         obsadpt.CreateSceneItem(scene_name,source_name,source_kind,source_settings)

#         # 作成したシーンアイテムIDを取得
#         item_id = obsadpt.GetObsItemId(scene_name,source_name)

#         # 位置とスケール設定
#         positions = {
#             "positionX": feat_x,
#             "positionY": feat_y,
#             "scaleX": feat_scale_X,
#             "scaleY": feat_scale_Y
#         }

#         # 位置とスケールをOBSに設定
#         obsadpt.SetSceneItemTransform(scene_name,item_id,positions)
#     else:
#         #print(f"{champ_source}は作成済み")
#         created_id = None


#     ##　チーム毎の偉業画像作成
#     # ORDERとCAHOSでループ
#     for team_side in ["ORDER", "CHAOS"]:

#         # シーン名
#         source_name = f"{item_id_prefix}_{team_side}_FEAT_OF_POWER"
#         # シーン種類
#         source_kind = "image_source"
#         # シーン設定
#         source_image = f"{image_folder}/feats/{team_side}_POWER.png"
#         source_settings = {"file": source_image}

        
#         # 作成済みかチェック
#         created_id = obsadpt.GetObsItemId(scene_name,source_name)

#         # なければ作る
#         if created_id is None:
#             # シーンアイテム作成
#             obsadpt.CreateSceneItem(scene_name,source_name,source_kind,source_settings)

#             # 作成したシーンアイテムIDを取得
#             item_id = obsadpt.GetObsItemId(scene_name,source_name)

#             # ORDERかCHAOSで位置決定
#             x = feats_order_x + 77
#             y = feats_base_y -12

#             # 位置とスケール設定
#             positions = {
#                 "positionX": x,
#                 "positionY": y,
#                 "scaleX": 0.4,
#                 "scaleY": 0.4
#             }

#             # 位置とスケールをOBSに設定
#             obsadpt.SetSceneItemTransform(scene_name,item_id,positions)
#         else:
#             created_id = None

#     ## 各チームの偉業作成
#     for i, feat in enumerate(feats):
#         for team_side in ["ORDER", "CHAOS"]:

#             # シーン名
#             source_name = f"{item_id_prefix}_{team_side}_{feat}"
#             # シーン種類
#             source_kind = "image_source"
#             # シーン設定
#             source_image = f"{image_folder}/feats/{team_side}_{feat}.png"
#             source_settings = {"file": source_image}

            
#             # 作成済みかチェック
#             created_id = obsadpt.GetObsItemId(scene_name,source_name)

#             # なければ作る
#             if created_id is None:
#                 # シーンアイテム作成
#                 obsadpt.CreateSceneItem(scene_name,source_name,source_kind,source_settings)

#                 # 作成したシーンアイテムIDを取得
#                 item_id = obsadpt.GetObsItemId(scene_name,source_name)

#                 # ORDERかCHAOSで位置決定
#                 if team_side == "ORDER":
#                     x = feats_order_x + (2 - i) * feats_spacing
#                 else:
#                     x = feats_chaos_x + i * feats_spacing


#                 # 位置とスケール設定
#                 positions = {
#                         "positionX": x,
#                         "positionY": feats_base_y,
#                         "scaleX": feats_scale_x,
#                         "scaleY": feats_scale_y
#                 }

#                 # 位置とスケールをOBSに設定
#                 obsadpt.SetSceneItemTransform(scene_name,item_id,positions)
#             else:
#                 #print(f"{source_name}は作成済み")
#                 created_id = None
