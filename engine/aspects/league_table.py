"""Таблица лиги и цель сезона: место, очки, отставание — триггер «1-е место в Высшей лиге»."""
from . import _paths  # noqa: F401
from .base import Aspect, Decision, READY, TODO

import export_state as ES


class LeagueTable(Aspect):
    key, title, group, when = "league_table", "Таблица и цель сезона", "Клуб", "после матча"
    status = {"read": READY, "decide": TODO, "act": READY}
    scripts = ["engine/export_state.py read_table()"]
    memory = ["LEAGUE_STAGE +0x18 COMP, +0x1C строки 0x50 байт, +0x20 число команд (MEMORY_MAP «Таблица»)"]
    todo = ["цель: 1-е место — когда Барановичи 1-е в Высшей лиге, удалить cron и сообщить пользователю",
            "сравнение с ожиданием совета", "прогноз очков, отставание → решения (усиление, тактика)"]

    def read(self):
        import json
        ES.export("FC Baranovichi")
        return json.load(open(ES.DATA / "state.json", encoding="utf-8")).get("table", {})

    def decide(self, state):
        return [Decision(self.key, "Обновить таблицу на пульте", f"место {state.get('position')}", priority=95)]

    def act(self, d):
        return True
