import asyncio
import base64
import logging
import os
import re
import subprocess

import requests

ROLES = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
DEFAULT_LOCKFILE = r"C:\Riot Games\League of Legends\lockfile"


def parse_names(value):
    return [name.strip() for name in re.split(r"[,、，\n]", value or "") if name.strip()]


def normalize_name(name):
    return re.sub(r"[\s'.\-]", "", name).lower()


def build_name_map(champions):
    name_map = {}
    for champ in champions:
        champ_id = champ.get("id")
        if not isinstance(champ_id, int) or champ_id <= 0:
            continue
        for key in (champ.get("name"), champ.get("alias")):
            if key:
                name_map[normalize_name(key)] = champ_id
    return name_map


def resolve_candidates(names, name_map, warned=None):
    resolved = []
    for name in names:
        champ_id = name_map.get(normalize_name(name))
        if champ_id is None:
            if warned is None or name not in warned:
                logging.warning("チャンピオン名を解決できません: %s", name)
                print(f"チャンピオン名を解決できません: {name}", flush=True)
                if warned is not None:
                    warned.add(name)
        else:
            resolved.append(champ_id)
    return resolved


def find_my_action(session, action_type, include_pending=False):
    """自分の進行中アクションを返す。include_pending なら未開始のものも対象。"""
    cell_id = session.get("localPlayerCellId")
    for group in session.get("actions", []):
        for action in group:
            if (action.get("actorCellId") == cell_id
                    and action.get("type") == action_type
                    and (action.get("isInProgress") or include_pending)
                    and not action.get("completed")):
                return action
    return None


def unavailable_ids(session):
    """BAN済み、および他プレイヤーがピック済みのチャンピオンID。"""
    cell_id = session.get("localPlayerCellId")
    bans = session.get("bans", {})
    ids = set(bans.get("myTeamBans", [])) | set(bans.get("theirTeamBans", []))
    for team in ("myTeam", "theirTeam"):
        for member in session.get(team, []):
            if member.get("cellId") != cell_id:
                ids.add(member.get("championId"))
    return ids


def my_assigned_role(session):
    cell_id = session.get("localPlayerCellId")
    for member in session.get("myTeam", []):
        if member.get("cellId") == cell_id:
            return (member.get("assignedPosition") or "").upper()
    return ""


def choose_champion(candidates, available_ids, excluded_ids=()):
    for champ_id in candidates:
        if champ_id in available_ids and champ_id not in excluded_ids:
            return champ_id
    return None


def read_lockfile(path):
    with open(path, encoding="utf-8") as f:
        _, _, port, password, protocol = f.read().strip().split(":")[:5]
    return protocol, int(port), password


def read_client_process():
    """起動中の LeagueClientUx から接続情報を取得する (Windows)。"""
    command = (
        "Get-CimInstance Win32_Process -Filter \"name='LeagueClientUx.exe'\" "
        "| Select-Object -First 1 -ExpandProperty CommandLine"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True, text=True, timeout=10,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    port = re.search(r"--app-port=(\d+)", result.stdout)
    token = re.search(r"--remote-auth-token=([\w-]+)", result.stdout)
    if not port or not token:
        return None
    return "https", int(port.group(1)), token.group(1)


class LoLChampSelectManager:
    def __init__(self):
        self.task = None
        self.session = None
        self.base_url = None
        self.name_map = None
        self.warned = set()
        self._reset_state()

    def _reset_state(self):
        self.accepted = False
        self.hovered = {}
        self.logged = set()

    async def onSetup(self):
        settings = {
            ("LoL_champ_select", "cs_auto_accept", "true"),
            ("LoL_champ_select", "cs_poll_interval", "1"),
            ("LoL_champ_select", "cs_lockfile_path", DEFAULT_LOCKFILE),
        }
        for role in ROLES:
            settings.add(("LoL_champ_select", f"cs_pick_{role}", ""))
            settings.add(("LoL_champ_select", f"cs_ban_{role}", ""))
        return settings

    async def initialize(self, obsadpt, settings):
        await self._stop()
        self.auto_accept = settings.get("cs_auto_accept", "true").strip().lower() == "true"
        self.interval = max(0.5, float(settings.get("cs_poll_interval", "1")))
        self.lockfile_path = settings.get("cs_lockfile_path", "").strip() or DEFAULT_LOCKFILE
        self.picks = {r: parse_names(settings.get(f"cs_pick_{r}", "")) for r in ROLES}
        self.bans = {r: parse_names(settings.get(f"cs_ban_{r}", "")) for r in ROLES}
        self.name_map = None
        self.warned = set()
        self._reset_state()
        self.task = asyncio.create_task(self._run())
        self.task.add_done_callback(self._report_task_error)

    async def onStopRequested(self, obsadpt, lolapi, current_game_state, current_player_data):
        await self._stop()

    async def onClose(self, obsadpt, lolapi, current_game_state, current_player_data):
        await self._stop()

    async def _stop(self):
        task, self.task = self.task, None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    @staticmethod
    def _report_task_error(task):
        if not task.cancelled() and task.exception() is not None:
            error = task.exception()
            logging.error("チャンピオン選択の自動化が停止しました",
                          exc_info=(type(error), error, error.__traceback__))
            print(f"チャンピオン選択の自動化が停止しました: {error}", flush=True)

    def _connect(self):
        info = None
        if os.path.exists(self.lockfile_path):
            info = read_lockfile(self.lockfile_path)
        else:
            info = read_client_process()
        if info is None:
            return False
        protocol, port, password = info
        self.base_url = f"{protocol}://127.0.0.1:{port}"
        token = base64.b64encode(f"riot:{password}".encode()).decode()
        self.http = requests.Session()
        self.http.headers["Authorization"] = f"Basic {token}"
        self.http.verify = False
        return True

    def _request(self, method, path, **kwargs):
        response = self.http.request(method, self.base_url + path, timeout=5, **kwargs)
        if response.status_code in (200, 204):
            return response.json() if response.content else {}
        return None

    async def _run(self):
        connected = False
        print("チャンピオン選択の自動化を開始します", flush=True)
        while True:
            try:
                if not connected:
                    connected = await asyncio.to_thread(self._connect)
                if connected:
                    await asyncio.to_thread(self._tick)
            except requests.RequestException:
                connected = False
                self._reset_state()
            except (OSError, ValueError, subprocess.SubprocessError):
                connected = False
            await asyncio.sleep(self.interval)

    def _tick(self):
        if self.auto_accept:
            self._handle_ready_check()
        session = self._request("GET", "/lol-champ-select/v1/session")
        if not session:
            self.hovered.clear()
            self.logged.clear()
            return
        self._handle_champ_select(session)

    def _handle_ready_check(self):
        check = self._request("GET", "/lol-matchmaking/v1/ready-check")
        if not check:
            self.accepted = False
        elif (check.get("state") == "InProgress"
              and check.get("playerResponse") == "None" and not self.accepted):
            if self._request("POST", "/lol-matchmaking/v1/ready-check/accept") is not None:
                self.accepted = True
                print("マッチングを承諾しました", flush=True)

    def _load_name_map(self):
        if self.name_map is None:
            champions = self._request(
                "GET", "/lol-game-data/assets/v1/champion-summary.json")
            if not champions:
                return False
            self.name_map = build_name_map(champions)
        return True

    def _log_once(self, key, message):
        if key not in self.logged:
            self.logged.add(key)
            print(message, flush=True)

    def _handle_champ_select(self, session):
        role = my_assigned_role(session)
        if role not in ROLES:
            return
        for action_type, table, path in (
            ("ban", self.bans, "/lol-champ-select/v1/bannable-champion-ids"),
            ("pick", self.picks, "/lol-champ-select/v1/pickable-champion-ids"),
        ):
            names = table[role]
            action = find_my_action(session, action_type)
            pre_hover = False
            if action is None and action_type == "pick":
                action = find_my_action(session, action_type, include_pending=True)
                pre_hover = action is not None
            if not names or action is None or not self._load_name_map():
                continue
            if pre_hover or action_type == "ban":
                # pickable は自分の番の前に空になることがあり、bannable もカスタム戦で
                # 実際より少なく返るため、BAN・ピック済みのみ除外する
                available = {c for c in self.name_map.values()} - unavailable_ids(session)
            else:
                available = self._request("GET", path)
                if not available:
                    # 取得失敗・空の場合は BAN・ピック済みのみ除外した全チャンピオンで代替する
                    self._log_once(f"{action_type}:{action['id']}:fallback",
                                   f"{action_type}: {path} が取得できないため全チャンピオンから選択します")
                    available = set(self.name_map.values()) - unavailable_ids(session)
            excluded = set()
            if action_type == "ban":
                members = session.get("myTeam", [])
                excluded = {m.get("championId") for m in members}
                excluded |= {m.get("championPickIntent") for m in members}
            champ_id = choose_champion(
                resolve_candidates(names, self.name_map, self.warned), set(available), excluded)
            if champ_id is None:
                candidates = resolve_candidates(names, self.name_map, self.warned)
                reasons = {
                    cid: [label for label, ok in (
                        ("選択不可", cid not in set(available)),
                        ("味方が選択中/ホバー中", cid in excluded)) if ok]
                    for cid in candidates
                }
                self._log_once(f"{action_type}:{action['id']}:none",
                               f"{action_type}: 選択可能な候補がありません: {names} {reasons}")
                continue
            if action.get("championId") == champ_id:
                continue
            if self.hovered.get(action["id"]) == champ_id:
                continue
            # completed は送らず、ホバーのみで確定しない
            if self._request("PATCH", f"/lol-champ-select/v1/session/actions/{action['id']}",
                             json={"championId": champ_id}) is not None:
                self.hovered[action["id"]] = champ_id
                print(f"{action_type}: championId={champ_id} を選択しました(未確定)", flush=True)
            else:
                self._log_once(f"{action_type}:{action['id']}:{champ_id}:rejected",
                               f"{action_type}: championId={champ_id} の選択が拒否されました")