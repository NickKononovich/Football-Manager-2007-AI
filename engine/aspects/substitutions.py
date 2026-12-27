"""Замены по ходу матча: травма (готово), усталость, счёт, тактические замены."""
from . import _paths  # noqa: F401
from .base import Aspect, Decision, READY, FOUND, TODO

import match as MA


class Substitutions(Aspect):
    key, title, group, when = "substitutions", "Замены", "Матч", "матч"
    status = {"read": READY, "decide": READY, "act": READY}
    scripts = ["auto/match.py substitute(out_idx, in_idx)", "auto/match.py handle_injury()"]
    memory = ["сессия [TACTIC_PANEL+0x70]: +0x61C 11×CLIENT_SUBSTITUTION, +0x6DC+k*0x68 байт +2 слот",
              "OK_DIALOG «There is still an injured player on the pitch.»"]
    todo = ["признак травмы найден: GAME_MATCH_PLAYER+0xDA2 = -1 (проверено 21.03)",
            "физсостояние игрока в матче — менять уставших после 60'",
            "тактические замены по счёту (проигрываем — нападающий, ведём — защитник)",
            "открыть экран тактики посреди матча через API (сейчас — только когда игра сама открыла)"]

    def read(self):
        import lineup as L
        team = L.first_team()
        return {"on_pitch": MA.match_players(team), "injured": MA.injured_on_pitch(team)}

    def decide(self, state):
        return [Decision(self.key, f"Заменить травмированного {n}", "травма", {"idx": k}, priority=5)
                for n, k in state.get("injured", [])]

    def act(self, d):
        import lineup as L
        MA.handle_injury(L.first_team())
        return True
