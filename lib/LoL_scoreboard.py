import csv

from obswebsocket import obsws, requests as obs_req
import json
import sys
from pathlib import Path
import pathlib

# ...（LoLRecordの関数やクラス定義は省略）...


def get_base_path():
    """プロジェクトルート（env フォルダがある場所）を返す"""
    if getattr(sys, "frozen", False):
        # PyInstaller onefile/onedir 実行時
        base = pathlib.Path(getattr(sys, "_MEIPASS", pathlib.Path(sys.executable).parent))
    else:
        # スクリプト実行時（lib/LoL_scoreboard.py から親ディレクトリ）
        base = pathlib.Path(__file__).parent.parent
    return base

# 以降は base_dir から直接 env に参照可能
# self.item_map = load_item_map(base_dir / "env" / "item_list.csv")

base_dir = get_base_path()

# obs フォルダは base_dir/obs を使う（Path オブジェクトで安全に結合）
image_folder = base_dir / "obs"

# シーンアイテムIDの接頭辞
item_id_prefix = "LOLSTM_SCORE"


# デバッグ用に起動時パスを出力（exe のときに正しい場所か確認）
print(f"LoL_scoreboard base_dir={base_dir} image_folder={image_folder}", flush=True)

scene_name ='LoL_game'

ORDER_COLOR = 16763961
CHAOS_COLOR = 4473855

class LoLScoreBoardDisplayManager:
    def __init__(self):
        print("観戦表示マネージャー初期化",flush=True)
        self.scene = 'LoL_game'

        self.item_map = load_item_map(base_dir / "env/item_list.csv")

        self.prev_structured_data = None

        self.team_color = {
            "ORDER": ORDER_COLOR,
            "CHAOS": CHAOS_COLOR
        }

    async def onSetup(self):
        add_settings = {
            ('LoL_scoreboard', 'SCORE_ITEM_DEL', 'n'),
        }
        return add_settings

    async def initialize(self,obsadpt,settings):
        self.SCORE_ITEM_DEL = settings['SCORE_ITEM_DEL']
        return

    async def onStart(self,obsadpt, lolapi,current_game_state,current_player_data):

        positions = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]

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
        create_player_sceneitems(obsadpt, scene_name, image_folder)

        # 実行部分
        players_data = lolapi.GetAllPlayers()
        structured_data = build_player_data(players_data, self.item_map)
        update_player_sceneitems(self,obsadpt, scene_name, structured_data, image_folder)
        self.prev_structured_data = structured_data

        # champion作成
        for i, pos in enumerate(positions):
            for team_side in ["ORDER", "CHAOS"]:

                ## チャンプ画像
                champ_source = f"{item_id_prefix}_{team_side}_{pos}_champ"
                item_id = obsadpt.GetObsItemId(scene_name,champ_source)
                obsadpt.SetSceneItemEnabled(scene_name,item_id,True)                

                # アイテム枠（7個）
                for j in range(7):
                    source_name = f"{item_id_prefix}_{team_side}_{pos}_item{j}"
                    item_id = obsadpt.GetObsItemId(scene_name,source_name)
                    obsadpt.SetSceneItemEnabled(scene_name,item_id,True)                

                # scores表示（テキスト）
                score_source = f"{item_id_prefix}_{team_side}_{pos}_scores"
                item_id = obsadpt.GetObsItemId(scene_name,score_source)
                obsadpt.SetSceneItemEnabled(scene_name,item_id,True)                

                # total_price表示（テキスト）
                price_source = f"{item_id_prefix}_{team_side}_{pos}_price"
                item_id = obsadpt.GetObsItemId(scene_name,price_source)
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
            update_player_sceneitems(self,obsadpt, scene_name, structured_data, image_folder)

        self.prev_structured_data = structured_data
        pass

    async def onEnd(self,obsadpt, lolapi,current_game_state,current_player_data):
        print("spectatedisplay終了",flush=True)

        # プレイヤーデータ非表示
        positions = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]

        # champion作成
        for i, pos in enumerate(positions):
            for team_side in ["ORDER", "CHAOS"]:

                ## チャンプ画像
                champ_source = f"{item_id_prefix}_{team_side}_{pos}_champ"
                item_id = obsadpt.GetObsItemId(scene_name,champ_source)
                obsadpt.SetSceneItemEnabled(scene_name,item_id,False)                

                # アイテム枠（7個）
                for j in range(7):
                    source_name = f"{item_id_prefix}_{team_side}_{pos}_item{j}"
                    item_id = obsadpt.GetObsItemId(scene_name,source_name)
                    obsadpt.SetSceneItemEnabled(scene_name,item_id,False)                

                # scores表示（テキスト）
                score_source = f"{item_id_prefix}_{team_side}_{pos}_scores"
                item_id = obsadpt.GetObsItemId(scene_name,score_source)
                obsadpt.SetSceneItemEnabled(scene_name,item_id,False)                

                # total_price表示（テキスト）
                price_source = f"{item_id_prefix}_{team_side}_{pos}_price"
                item_id = obsadpt.GetObsItemId(scene_name,price_source)
                obsadpt.SetSceneItemEnabled(scene_name,item_id,False)                

        item_id = obsadpt.GetObsItemId(scene_name,f"{item_id_prefix}_FRAME")
        obsadpt.SetSceneItemEnabled(scene_name,item_id,False)


    async def onClose(self,obsadpt, lolapi,current_game_state,current_player_data):
        await self.onEnd(obsadpt, lolapi,current_game_state,current_player_data)

        if self.SCORE_ITEM_DEL == 'y':
            print("LoLTopBar displayシーンアイテム削除開始",flush=True)
            obsadpt.DeleteSceneItemsByPrefix(scene_name,item_id_prefix)



# CSV読み込み: itemID -> {"name": ..., "total_gold": ...}
def load_item_map(filepath):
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
    order_count = 1
    chaos_count = 1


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



        # custmとかでロール選択できないときの暫定pos対応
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

        # custmとかでロール選択できないときの暫定pos対応
        if team == "ORDER":
            order_count += 1
        else:
            chaos_count += 1

    return player_dict


def create_player_sceneitems(obsadpt, scene_name, image_folder):
    # ポジション順
    rolls = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]


    item_spacing = 20
    row_spacing = 36
    ally_base_x = 25    # 左端からの位置。ここが起点（のはず）
    enemy_base_x = 430
    base_y = 885
    scale_X = 0.3
    scale_Y = 0.3

    created_id = None

    score_x = -1
    score_y = 830
    score_scale_X = 0.5
    score_scale_Y = 0.5

    ## スコアボード背景作成
    # シーン名
    source_name = f"{item_id_prefix}_FRAME"
    # シーン種類
    source_kind = "image_source"
    # シーン設定
    source_image = f"{image_folder}/LOL_SCORE.png"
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
        
        # 位置とスケール設定
        positions = {
                "positionX": score_x,
                "positionY": score_y,
                "scaleX": score_scale_X,
                "scaleY": score_scale_Y
        }

        # 位置とスケールをOBSに設定
        obsadpt.SetSceneItemTransform(scene_name,item_id,positions)
    else:
        #print(f"{champ_source}は作成済み")
        created_id = None

    ## champion作成
    #　ポジション毎にループ
    for i, pos in enumerate(rolls):
        for team_side in ["ORDER", "CHAOS"]:
            y = base_y + i * row_spacing


            # シーン名
            source_name = f"{item_id_prefix}_{team_side}_{pos}_champ"
            # シーン種類
            source_kind = "image_source"
            # シーン設定
            source_image = f"{image_folder}/champion/empty.png"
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
                    champ_x = ally_base_x + 6.5 * item_spacing + item_spacing  # アイテム右側
                else:
                    champ_x = enemy_base_x - item_spacing * 6                # アイテム左側
                
                # 位置とスケール設定
                positions = {
                        "positionX": champ_x +45,
                        "positionY": y,
                        "scaleX": scale_X - 0.1,
                        "scaleY": scale_Y - 0.1
                }

                # 位置とスケールをOBSに設定
                obsadpt.SetSceneItemTransform(scene_name,item_id,positions)
            else:
                #print(f"{source_name}は作成済み")
                created_id = None

            ## アイテム枠（7個）
            for j in range(7):

                # シーン名
                source_name = f"{item_id_prefix}_{team_side}_{pos}_item{j}"
                # シーン種類
                source_kind = "image_source"
                # シーン設定
                source_image = f"{image_folder}/item/empty.png"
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
                        x = ally_base_x + (6 - j) * item_spacing
                    else:
                        x = enemy_base_x + 0  + j * item_spacing
                    
                    # 位置とスケール設定
                    positions = {
                            "positionX": x,
                            "positionY": y,
                            "scaleX": scale_X,
                            "scaleY": scale_Y
                    }

                    # 位置とスケールをOBSに設定
                    obsadpt.SetSceneItemTransform(scene_name,item_id,positions)

                else:
                    #print(f"{source_name}は作成済み")
                    created_id = None

            ## scores表示（テキスト）
            # シーン名
            source_name = f"{item_id_prefix}_{team_side}_{pos}_scores"
            # シーン種類
            source_kind = "text_gdiplus_v3"
            # シーン設定
            source_image = f"{image_folder}/item/empty.png"
            source_settings = {
                        "text": "0/0/0",
                        "color": ORDER_COLOR if team_side == "ORDER" else CHAOS_COLOR,
                        "font":{
                            "facd":"arial",
                            "size": 50
                            }
            }

            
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
                    score_x = ally_base_x + item_spacing * 7 + 5   # アイテム右側
                else:
                    score_x = enemy_base_x - item_spacing * 2 - 0  # アイテム左側
                
                # 位置とスケール設定
                positions = {
                        "positionX": score_x  if team_side == "ORDER" else score_x ,
                        "positionY": y + 5,
                        "scaleX": scale_X,
                        "scaleY": scale_Y
                }

                # 位置とスケールをOBSに設定
                obsadpt.SetSceneItemTransform(scene_name,item_id,positions)
            else:
                #print(f"{score_source}は作成済み")
                created_id = None

            # total_price表示（テキスト）
            # シーン名
            source_name = f"{item_id_prefix}_{team_side}_{pos}_price"
            # シーン種類
            source_kind = "text_gdiplus_v3"
            # シーン設定
            source_image = f"{image_folder}/item/empty.png"
            source_settings = {
                        "text": "0G",
                        "color": ORDER_COLOR if team_side == "ORDER" else CHAOS_COLOR,
                        "font":{
                            "facd":"arial",
                            "size": 50
                        }
            }

            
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
                    price_x = ally_base_x + item_spacing * 11
                else:
                    price_x = enemy_base_x - item_spacing * 2
                
                # 位置とスケール設定
                positions = {
                        "positionX": price_x + 10 if team_side == "ORDER" else price_x -75 ,
                        "positionY": y + 5,
                        "scaleX": scale_X,
                        "scaleY": scale_Y
                }

                # 位置とスケールをOBSに設定
                obsadpt.SetSceneItemTransform(scene_name,item_id,positions)
            else:
                #print(f"{price_source}は作成済み")
                created_id = None
    


    
def update_player_sceneitems(self,obsadpt, scene_name, player_dict, image_folder):
    # ポジション順
    positions = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]

    for riotid, data in player_dict.items():
        team = data["team"]
        pos = data["position"]
        champ_name = data["championName"]
        items = data["items"]
        total_price = data["total_price"]
        level = data["level"]
        scores = data["scores"]


        # チャンプ画像更新
        champ_source = f"{item_id_prefix}_{team}_{pos}_champ"
        champ_path = f"{image_folder}/champion/{champ_name}.png"
        champ_path = champ_path.encode("utf-8").decode("utf-8")  # 明示的にUTF-8

        obsadpt.SetInputSettings(champ_source,{"file": champ_path})

        # アイテム画像更新
        for j in range(7):
            source_name = f"{item_id_prefix}_{team}_{pos}_item{j}"
            if j < len(items):
                item_id = items[j]["itemID"]
                image_path = f"{image_folder}/items/{item_id}.png"
            else:
                image_path = f"{image_folder}/items/empty.png"

            obsadpt.SetInputSettings(source_name,{"file": image_path})

        # total_price更新
        price_source = f"{item_id_prefix}_{team}_{pos}_price"
        
        champ_total_price = round( total_price / 1000,1)
        obsadpt.SetInputSettings(price_source,{"text": f"{champ_total_price}G","color":self.team_color[team]})

        # score更新
        score_source = f"{item_id_prefix}_{team}_{pos}_scores"
        champ_score = f"{scores.get('kills',0)}/{scores.get('deaths',0)}/{scores.get('assists',0)}"

        obsadpt.SetInputSettings(score_source,{"text": f"{champ_score}","color":self.team_color[team]})
pass


def has_player_data_changed(structured_data,prev_structured_data):
    curr_json = json.dumps(structured_data,sort_keys=True)
    prev_json = json.dumps(prev_structured_data,sort_keys=True)
    return prev_json != curr_json

