"""Состав на матч: выбор 4-4-2 движком и постановка командами игры (проверено данными матча)."""
import json

from . import _paths  # noqa: F401
from ._paths import ROOT
from .base import Aspect, Decision, READY

import rating as R


class Lineup(Aspect):
    key, title, group, when = "lineup", "Состав на матч", "Игроки", "день матча"
    status = {"read": READY, "decide": READY, "act": READY}
    scripts = ["engine/rating.py --xi", "auto/lineup.py", "auto/advance.py match_day()", "auto/match.py check"]
    memory = ["TEAM_SCREEN отложенное изменение +0x15A8 + команда 0x570620 (атомарно /call pre=)",
              "GAME_MATCH_PLAYER +0x46 на поле, +0x914 индекс заявки"]
    todo = ["исключать недоступных (aspects/availability)", "капитан", "схема из aspects/tactics, а не всегда 4-4-2"]

    def read(self):
        gd, pl = R.squad()
        return {"date": gd, "players": pl}

    def decide(self, state):
        xi, subs = R.pick_442(state["players"])
        return [Decision(self.key, "Состав 4-4-2", "сила в роли (rating.py)",
                         {"xi": [p["name"] for p in xi], "subs": [p["name"] for p in subs]}, priority=20)]

    def act(self, d):
        cfg = {"xi": d.args["xi"], "subs": d.args["subs"], "pause": 0.5, "source": "aspects/lineup"}
        json.dump(cfg, open(ROOT / "auto" / "lineup_current.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return True               # ставит advance.match_day() в день матча
