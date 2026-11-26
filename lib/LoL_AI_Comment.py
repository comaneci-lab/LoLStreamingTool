import os
import datetime
import json
import requests

import time
import asyncio

import copy
import sys
from pathlib import Path

from openai import OpenAI

pre_position ={
    1:"TOP",
    2:"JUNGLE",
    3:"MIDDLE",
    4:"BOTTOM",
    5:"UTILITY"
}

pre_team = {
    1:"blue",
    2:"red"
}

def get_base_path():
    if getattr(sys, 'frozen', False):
        return Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent

def extract_team_pos_price(player_dict: dict) -> dict:

    # build_player_data の出力を正規化するマップ
    POSITION_MAP = {
        "TOP": "TOP",
        "JUNGLE": "JUNGLE",
        "MIDDLE": "MIDDLE",
        "BOTTOM": "BOTTOM",
        "UTILITY": "UTILITY",
        "": None,
        None: None
    }

    result = {}

    for data in player_dict.values():

        # 正規化できない（空など）はスキップ
        if data["position"] is None:
            continue

        team    = data["team"]
        pos     = data["position"]
        price   = data["total_price"]

        result[(team, pos)] = price

    return result




def generate_diff(prev_dict: dict, curr_dict: dict) -> dict:
    """
    team × pos の total_price の差分を返す
    例: {("ORDER","MID"): +0.6, ...}
    """

    diff = {}

    for key in curr_dict.keys():
        prev_val = prev_dict.get(key, 0)
        curr_val = curr_dict[key]
        diff[key] = round((curr_val - prev_val) / 1000, 1)  # k単位で差分

   

    return diff

def diff_to_text(diff: dict) -> str:
    teams = ["ORDER", "CHAOS"]
    positions = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]

    lines = []

    for team in teams:
        parts = []
        print(f"チーム: {team}", flush=True)
        for pos in positions:
            val = diff.get((team, pos), 0)
            sign = "+" if val > 0 else ""
            parts.append(f"{pos}={sign}{val}")
        lines.append(f"{team}:{','.join(parts)}")

    return "\n".join(lines)



def game_state_to_text(state: dict) -> str:
    def team_line(team: dict) -> str:
        return (
            f"{team.get('gold',0)}g "
            f"{team.get('kills',0)}k "
            f"{team.get('towers',0)}t "
            f"{team.get('dragons',0)}d "
            f"{team.get('barons',0)}b"
        )

    blue = team_line(state.get("blue", {}))
    red = team_line(state.get("red", {}))

    return f"blue {blue}\nred {red}"

def player_data_to_text(team_pos_price: dict) -> str:
    teams = ["ORDER", "CHAOS"]
    positions = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]

    lines = []

    for team in teams:
        parts = []
        for pos in positions:
            price = team_pos_price.get((team, pos), 0)
            price_k = round(price / 1000, 1)
            parts.append(f"{pos}={price_k}")
        lines.append(f"{team}:{','.join(parts)}")

    return "\n".join(lines)


def convert_game_states(prev_state, current_state):
    prev_text = game_state_to_text(prev_state) if prev_state else "none"
    curr_text = game_state_to_text(current_state)
    return f"previous:\n{prev_text}\n\ncurrent:\n{curr_text}"


def generate_commentary(SYSTEM_PROMPT, BASE_PROMPT, url, model, text_state, new_events):

    if not isinstance(new_events, str):
        new_events = str(new_events)

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                BASE_PROMPT
                + "\n\n"
                + text_state
            )
        }
    ]


    api_key = (get_base_path() / "key" / "groq_api_key.txt").read_text(encoding="utf-8").strip()
    client = OpenAI(api_key=api_key, base_url="https://api.groq.com/openai/v1")
    response = client.chat.completions.create(
        model=model.strip(),   # ← 改行混入対策
        messages=messages,
        max_tokens=300,
        temperature=0.7
    )

    # print("AI応答:", response, flush=True)

    # ★ ここが重要：辞書ではなくオブジェクト
    return response.choices[0].message.content.strip()


class LoL_AI_Comment:
    def __init__(self):
        print("Jsonマネージャー初期化",flush=True)
        self.eventID = 0
        self.last_ai_call = 0
        self.SYSTEM_PROMPT = ""
        self.BASE_PROMPT = ""
        self.previous_game_state = None
        self.prev_team_pos_price = None

        return


    async def async_generate_and_output(self, current_game_state, current_player_data, new_events, obsadpt):
        loop = asyncio.get_event_loop()

        text_state = convert_game_states(
            self.previous_game_state.to_dict() if self.previous_game_state else None,
            current_game_state.to_dict()
        )

        # team × pos の total_price を抽出
        curr_player_data = extract_team_pos_price(current_game_state.structure)

        # 差分を計算
        if self.prev_team_pos_price is not None:
            text_state += "\n\n" + "lane_diff:"
            diff = generate_diff(self.prev_team_pos_price, curr_player_data)
            diff_text = diff_to_text(diff)
            text_state += "\n" + diff_text
        

        print("ゲーム状態:", text_state, flush=True)

        # 重いAI処理をスレッドに逃がす
        commentary = await loop.run_in_executor(
            None,
            lambda: generate_commentary(self.SYSTEM_PROMPT, self.BASE_PROMPT, self.url, self.model, text_state, new_events)
        )

        print("実況文:", commentary, flush=True)
        filewrite(self, commentary, "Loop")

        obsadpt.SetSceneItemEnabled(self.scene_name, self.item_id, True)
        time.sleep(self.display_interbal)
        obsadpt.SetSceneItemEnabled(self.scene_name, self.item_id, False)

        self.previous_game_state = copy.deepcopy(current_game_state)
        self.prev_team_pos_price = copy.deepcopy(curr_player_data)


    async def onSetup(self):
        add_settings = {
            ('LoL_AI_Comment', 'url', 'http://localhost:1234/v1/chat/completions'),
            ('LoL_AI_Comment', 'model', 'llama-3.1-8b-instant'),
            ('LoL_AI_Comment', 'file_dir', str(get_base_path() / 'test' / 'LoL_AI_Comment.txt')),
            ('LoL_AI_Comment', 'commentary_interval', '60.0'),
            ('LoL_AI_Comment', 'display_interbal', '10.0'),
            ('LoL_AI_Comment', 'scene_name', 'LoL_game'),
            ('LoL_AI_Comment', 'source_name', 'AI_Comment')
        }
        return add_settings
    
    async def initialize(self,obsadpt,settings):
        self.url                    = settings['url']
        self.model                  = settings['model']
        self.file_dir               = settings['file_dir']
        self.commentary_interval    = float(settings['commentary_interval'])
        self.display_interbal       = float(settings['display_interbal'])
        self.scene_name             = settings['scene_name']
        self.source_name            = settings['source_name']

        self.item_id = obsadpt.GetObsItemId(self.scene_name, self.source_name)

        obsadpt.SetSceneItemEnabled(self.scene_name, self.item_id, False)


        return

    async def onStart(self,obsadpt, lolapi,current_game_state,current_player_data):

        self.eventID = 0
        self.last_ai_call = 0
        self.SYSTEM_PROMPT = ""
        self.BASE_PROMPT = ""
        self.previous_game_state = None
        self.prev_team_pos_price = None


        self.SYSTEM_PROMPT = fileread(self, "SYSTEM_PROMPT.txt")
        self.BASE_PROMPT = fileread(self, "BASE_PROMPT.txt")
        new_events, self.eventID = lolapi.CheckNewEventByID(self.eventID)

        # AI を非同期タスクとして実行
        asyncio.create_task(self.async_generate_and_output(current_game_state,current_player_data, new_events, obsadpt))

    async def onLoop(self, obsadpt, lolapi, current_game_state, current_player_data):


        # クールダウン（60秒に1回）
        if time.time() - getattr(self, "last_ai_call", 0) < self.commentary_interval:
            return
        self.last_ai_call = time.time()

        new_events, self.eventID = lolapi.CheckNewEventByID(self.eventID)

        # AI を非同期タスクとして実行
        asyncio.create_task(self.async_generate_and_output(current_game_state,current_player_data, new_events, obsadpt))

        

    async def onEnd(self,obsadpt, lolapi,current_game_state,current_player_data):
        self.eventID = 0
        self.last_ai_call = 0
        self.SYSTEM_PROMPT = ""
        self.BASE_PROMPT = ""
        filewrite(self, "", "Loop")

        return



    async def onClose(self,obsadpt, lolapi,current_game_state,current_player_data):
        return

def filewrite(self, text, trigger):
    try:
        output_file = get_base_path() / "test" / "LoL_.txt"
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(text)  # ← これだけでOK

    except Exception as e:
        print(f"ファイル名の変更に失敗しました: {e}", flush=True)


    return

def fileread(self,filename):
    try:
        input_file = get_base_path() / "test" / filename
        with open(input_file, "r", encoding="utf-8") as f:
            text = f.read()  # ← これだけでOK

        return text

    except Exception as e:
        print(f"ファイルの読み込みに失敗しました: {e}", flush=True)
        return None
