import asyncio
import copy
import json
import logging
import sys
import time
from pathlib import Path

from openai import OpenAI


TEAMS = ("ORDER", "CHAOS")
OBJECTIVES = {
    "TurretKilled": "towers",
    "DragonKill": "dragons",
    "BaronKill": "barons",
    "HeraldKill": "heralds",
    "HordeKill": "void_grubs",
    "AtakhanKill": "atakhan",
    "InhibKilled": "inhibitors",
}
COMMENTARY_EVENTS = set(OBJECTIVES) | {"ChampionKill"}


def get_base_path():
    if getattr(sys, 'frozen', False):
        return Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def build_commentary_snapshot(api_data):
    """Build a snapshot using only facts available in one Live Client response."""
    players = api_data.get("allPlayers")
    events = api_data.get("events", {}).get("Events")
    game_time = api_data.get("gameData", {}).get("gameTime")
    if not isinstance(players, list) or not players or not isinstance(events, list) or game_time is None:
        raise ValueError("AI実況に必要なプレイヤー、イベント、試合時間が取得できません")

    identities = {}
    team_players = {team: [] for team in TEAMS}
    for player in players:
        team = player.get("team")
        if team not in team_players:
            continue
        champion = player.get("championName")
        for key in ("riotId", "riotIdGameName", "summonerName"):
            name = player.get(key)
            if name:
                # Ambiguous identifiers must not be attributed to either team.
                if name not in identities:
                    identities[name] = (team, champion)
                elif identities[name] != (team, champion):
                    identities[name] = None

        items = player.get("items")
        scores = player.get("scores") or {}
        team_players[team].append({
            "champion": champion,
            "position": player.get("position") if player.get("position") not in ("", "NONE") else None,
            "level": player.get("level"),
            "kills": scores.get("kills"),
            "deaths": scores.get("deaths"),
            "assists": scores.get("assists"),
            "cs": scores.get("creepScore"),
            "items": [
                {"name": item.get("displayName"), "id": item.get("itemID"), "count": item.get("count", 1)}
                for item in items
            ] if isinstance(items, list) else None,
        })

    objective_counts = {team: {name: 0 for name in OBJECTIVES.values()} for team in TEAMS}
    unassigned = {name: 0 for name in OBJECTIVES.values()}
    relevant_events = []
    for event in events:
        event_name = event.get("EventName")
        if event_name not in COMMENTARY_EVENTS:
            continue
        killer = identities.get(event.get("KillerName"))
        victim = identities.get(event.get("VictimName"))
        if event_name in OBJECTIVES:
            objective = OBJECTIVES[event_name]
            if killer:
                objective_counts[killer[0]][objective] += 1
            else:
                unassigned[objective] += 1
        relevant_events.append({
            "id": event.get("EventID"),
            "time": event.get("EventTime"),
            "event": event_name,
            "team": killer[0] if killer else None,
            "champion": killer[1] if killer else None,
            "victim": victim[1] if victim else None,
            "dragon_type": event.get("DragonType") or event.get("dragonType"),
            "stolen": event.get("Stolen"),
        })

    teams = {}
    for team in TEAMS:
        members = team_players[team]
        kills = [p["kills"] for p in members]
        teams[team] = {
            "kills": sum(kills) if members and all(isinstance(v, (int, float)) for v in kills) else None,
            "objectives_attributed": objective_counts[team],
            "players": members,
        }

    return {
        "game_time_seconds": game_time,
        "game_mode": api_data.get("gameData", {}).get("gameMode"),
        "map": api_data.get("gameData", {}).get("mapName"),
        "teams": teams,
        "unattributed_objectives": unassigned,
        "events": relevant_events,
    }


def commentary_input(snapshot, previous, last_event_id, initial_event_cutoff=None):
    if initial_event_cutoff is None:
        initial_event_cutoff = snapshot["game_time_seconds"] - 180
    recent = [
        event for event in snapshot["events"]
        if isinstance(event["id"], int) and event["id"] > last_event_id
        and (previous is not None or (
            isinstance(event["time"], (int, float))
            and event["time"] >= initial_event_cutoff
        ))
    ]
    current = {key: value for key, value in snapshot.items() if key != "events"}
    return json.dumps({
        "previous": previous,
        "current": current,
        "recent_events": recent,
    }, ensure_ascii=False, separators=(",", ":"))


def generate_commentary(SYSTEM_PROMPT, BASE_PROMPT, url, model, text_state, new_events):
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": BASE_PROMPT + "\n\n" + text_state},
    ]
    api_key = (get_base_path() / "key" / "groq_api_key.txt").read_text(encoding="utf-8").strip()
    client = OpenAI(api_key=api_key, base_url="https://api.groq.com/openai/v1")
    response = client.chat.completions.create(
        model=model.strip(),
        messages=messages,
        max_tokens=2048,
        temperature=0.7,
    )
    return response.choices[0].message.content.strip()


class LoL_AI_Comment:
    def __init__(self):
        self.eventID = -1
        self.last_ai_call = 0
        self.SYSTEM_PROMPT = ""
        self.BASE_PROMPT = ""
        self.previous_game_state = None
        self.commentary_task = None
        self.active = False
        self.initial_event_cutoff = None

    async def async_generate_and_output(self, snapshot, event_id, obsadpt):
        text_state = commentary_input(
            snapshot, self.previous_game_state, self.eventID, self.initial_event_cutoff
        )
        print("ゲーム状態:", text_state, flush=True)
        commentary = await asyncio.get_running_loop().run_in_executor(
            None,
            lambda: generate_commentary(
                self.SYSTEM_PROMPT, self.BASE_PROMPT, self.url, self.model, text_state, []
            ),
        )
        print("実況文:", commentary, flush=True)
        filewrite(self, commentary, "Loop")
        self.previous_game_state = {
            key: value for key, value in snapshot.items() if key != "events"
        }
        self.eventID = event_id
        obsadpt.SetSceneItemEnabled(self.scene_name, self.item_id, True)
        try:
            await asyncio.sleep(self.display_interbal)
        finally:
            obsadpt.SetSceneItemEnabled(self.scene_name, self.item_id, False)

    @staticmethod
    def report_task_error(task):
        if not task.cancelled():
            error = task.exception()
            if error is not None:
                logging.error("AI実況の生成または出力に失敗しました",
                              exc_info=(type(error), error, error.__traceback__))

    def schedule_commentary(self, lolapi, obsadpt):
        if self.commentary_task and not self.commentary_task.done():
            return
        try:
            api_data = copy.deepcopy(lolapi.api_data)
            if not isinstance(api_data, dict):
                raise ValueError("AI実況に必要なLive Clientデータが取得できません")
            snapshot = build_commentary_snapshot(api_data)
            events = api_data["events"]["Events"]
            event_ids = [event["EventID"] for event in events if isinstance(event.get("EventID"), int)]
            event_id = max(event_ids, default=self.eventID)
        except (KeyError, TypeError, ValueError):
            logging.exception("AI実況用の試合データを集約できません")
            return
        self.last_ai_call = time.monotonic()
        if self.initial_event_cutoff is None:
            self.initial_event_cutoff = snapshot["game_time_seconds"] - 180
        self.commentary_task = asyncio.create_task(
            self.async_generate_and_output(snapshot, event_id, obsadpt)
        )
        self.commentary_task.add_done_callback(self.report_task_error)

    async def onSetup(self):
        return {
            ('LoL_AI_Comment', 'url', 'http://localhost:1234/v1/chat/completions'),
            ('LoL_AI_Comment', 'model', 'llama-3.1-8b-instant'),
            ('LoL_AI_Comment', 'file_dir', str(get_base_path() / 'test' / 'LoL_AI_Comment.txt')),
            ('LoL_AI_Comment', 'commentary_interval', '60.0'),
            ('LoL_AI_Comment', 'display_interbal', '10.0'),
            ('LoL_AI_Comment', 'scene_name', 'LoL_game'),
            ('LoL_AI_Comment', 'source_name', 'AI_Comment')
        }

    async def initialize(self, obsadpt, settings):
        self.url = settings['url']
        self.model = settings['model']
        self.file_dir = settings['file_dir']
        self.commentary_interval = float(settings['commentary_interval'])
        self.display_interbal = float(settings['display_interbal'])
        self.scene_name = settings['scene_name']
        self.source_name = settings['source_name']
        self.item_id = obsadpt.GetObsItemId(self.scene_name, self.source_name)
        obsadpt.SetSceneItemEnabled(self.scene_name, self.item_id, False)

    async def onStart(self, obsadpt, lolapi, current_game_state, current_player_data):
        self.active = True
        self.eventID = -1
        self.last_ai_call = 0
        self.previous_game_state = None
        self.initial_event_cutoff = None
        self.SYSTEM_PROMPT = fileread(self, "SYSTEM_PROMPT.txt")
        self.BASE_PROMPT = fileread(self, "BASE_PROMPT.txt")
        self.schedule_commentary(lolapi, obsadpt)

    async def onLoop(self, obsadpt, lolapi, current_game_state, current_player_data):
        if not self.active:
            return
        if time.monotonic() - self.last_ai_call < self.commentary_interval:
            return
        self.schedule_commentary(lolapi, obsadpt)

    async def onEnd(self, obsadpt, lolapi, current_game_state, current_player_data):
        self.active = False
        if self.commentary_task and not self.commentary_task.done():
            self.commentary_task.cancel()
            try:
                await self.commentary_task
            except asyncio.CancelledError:
                pass
        self.commentary_task = None
        self.eventID = -1
        self.last_ai_call = 0
        self.previous_game_state = None
        self.initial_event_cutoff = None
        self.SYSTEM_PROMPT = ""
        self.BASE_PROMPT = ""
        filewrite(self, "", "Loop")

    async def onClose(self, obsadpt, lolapi, current_game_state, current_player_data):
        await self.onEnd(obsadpt, lolapi, current_game_state, current_player_data)


def filewrite(self, text, trigger):
    try:
        output_file = get_base_path() / "test" / "LoL_.txt"
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(text)
    except OSError:
        logging.exception("AI実況ファイルの書き込みに失敗しました")
        raise


def fileread(self, filename):
    input_file = get_base_path() / "test" / filename
    return input_file.read_text(encoding="utf-8")
