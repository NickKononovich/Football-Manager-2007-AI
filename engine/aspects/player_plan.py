"""Индивидуальные решения по игрокам: развитие, роль, игровая практика, аренда, продажа — из вердиктов rating.py."""
from . import _paths  # noqa: F401
from .base import Aspect, Decision, READY, TODO

import rating as R


class PlayerPlan(Aspect):
    key, title, group, when = "player_plan", "Индивидуальные решения по игрокам", "Игроки", "неделя"
    status = {"read": READY, "decide": READY, "act": TODO}
    scripts = ["engine/rating.py verdicts()"]
    memory = ["вердикты: основа / развивать / ротация / продать / резерв (с причиной)"]
    todo = ["индивидуальная тренировка (aspects/training)", "аренда молодых (экран игрока → Transfer → Loan)",
            "выставить на трансфер/в аренду (статус игрока)", "перевод в резерв/основу (TEAM_SCREEN → Baranovichi Res.)",
            "проверка эффекта через месяц (рост атрибутов)"]

    def read(self):
        gd, pl = R.squad()
        xi, subs = R.pick_442(pl)
        R.verdicts(pl, xi, subs)
        return {"players": pl}

    def decide(self, state):
        out = []
        for p in state["players"]:
            v = p.get("verdict")
            if v == "развивать":
                out.append(Decision(self.key, f"Развивать {p['name']}", p["verdict_why"],
                                    {"player": p["name"], "plan": "игровая практика + индивидуальная тренировка"},
                                    executable=False))
            elif v == "продать / освободить":
                out.append(Decision(self.key, f"Выставить на продажу {p['name']}", p["verdict_why"],
                                    {"player": p["name"]}, executable=False))
        return out
