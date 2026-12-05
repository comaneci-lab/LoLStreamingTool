import sys
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT / "lib"))

import LoL_champ_select as cs


class FakeLCU:
    def __init__(self, session, ready=None, pickable=(), bannable=()):
        self.routes = {
            "/lol-champ-select/v1/session": session,
            "/lol-matchmaking/v1/ready-check": ready,
            "/lol-champ-select/v1/pickable-champion-ids": list(pickable),
            "/lol-champ-select/v1/bannable-champion-ids": list(bannable),
            "/lol-game-data/assets/v1/champion-summary.json": [
                {"id": 103, "name": "Ahri", "alias": "Ahri"},
                {"id": 134, "name": "Syndra", "alias": "Syndra"},
                {"id": 62, "name": "Wukong", "alias": "MonkeyKing"},
            ],
        }
        self.calls = []

    def __call__(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if method == "GET":
            return self.routes.get(path)
        return {}


def make_manager(lcu):
    m = cs.LoLChampSelectManager()
    m.auto_accept = True
    m.name_map = None
    m.picks = {r: [] for r in cs.ROLES}
    m.bans = {r: [] for r in cs.ROLES}
    m._request = lcu
    return m


def session(role="MIDDLE", action_type="pick", team_hover=0):
    return {
        "localPlayerCellId": 0,
        "myTeam": [{"cellId": 0, "assignedPosition": role, "championId": 0, "championPickIntent": 0},
                   {"cellId": 1, "assignedPosition": "TOP", "championId": 0,
                    "championPickIntent": team_hover}],
        "actions": [[{"id": 5, "actorCellId": 0, "type": action_type,
                      "championId": 0, "isInProgress": True, "completed": False}]],
    }


def patches(lcu):
    return [c for c in lcu.calls if c[0] == "PATCH"]


class ChampSelectTests(unittest.TestCase):
    def test_accepts_ready_check_once(self):
        lcu = FakeLCU(None, ready={"state": "InProgress", "playerResponse": "None"})
        m = make_manager(lcu)
        m._tick()
        m._tick()
        posts = [c for c in lcu.calls if c[0] == "POST"]
        self.assertEqual([c[1] for c in posts], ["/lol-matchmaking/v1/ready-check/accept"])

    def test_pick_falls_back_and_never_completes(self):
        lcu = FakeLCU(session(), pickable=[134])
        m = make_manager(lcu)
        m.picks["MIDDLE"] = ["ahri", "Syndra", "Nope"]
        m._tick()
        m._tick()
        self.assertEqual(len(patches(lcu)), 1)
        self.assertEqual(patches(lcu)[0][2]["json"], {"championId": 134})

    def test_pick_hovers_before_own_turn_excluding_banned(self):
        sess = session(action_type="pick")
        sess["actions"][0][0]["isInProgress"] = False
        sess["bans"] = {"myTeamBans": [103], "theirTeamBans": []}
        lcu = FakeLCU(sess, pickable=[])
        m = make_manager(lcu)
        m.picks["MIDDLE"] = ["Ahri", "Syndra"]
        m._tick()
        self.assertEqual(patches(lcu)[0][2]["json"], {"championId": 134})

    def test_ban_skips_ally_hover(self):
        lcu = FakeLCU(session(action_type="ban", team_hover=103), bannable=[103, 62])
        m = make_manager(lcu)
        m.bans["MIDDLE"] = ["Ahri", "MonkeyKing"]
        m._tick()
        self.assertEqual(patches(lcu)[0][2]["json"], {"championId": 62})

    def test_unspecified_or_unassigned_role_does_nothing(self):
        for role in ("JUNGLE", ""):
            lcu = FakeLCU(session(role=role), pickable=[103])
            m = make_manager(lcu)
            m.picks["MIDDLE"] = ["Ahri"]
            m._tick()
            self.assertEqual(patches(lcu), [])

    def test_unresolvable_name_does_nothing(self):
        lcu = FakeLCU(session(), pickable=[103])
        m = make_manager(lcu)
        m.picks["MIDDLE"] = ["Unknown"]
        m._tick()
        self.assertEqual(patches(lcu), [])


if __name__ == "__main__":
    unittest.main()
