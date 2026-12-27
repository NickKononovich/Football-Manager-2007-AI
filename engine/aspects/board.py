"""Совет директоров: ожидания, доверие, запросы (бюджет, тренеры, стадион, молодёжь), бюджеты."""
from . import _paths  # noqa: F401
from .base import Aspect, NotDone, TODO


class Board(Aspect):
    key, title, group, when = "board", "Совет директоров", "Клуб", "месяц"
    status = {"read": TODO, "decide": TODO, "act": TODO}
    memory = ["меню Manager → … (Board / Confidence — не разобрано)", "ожидание сезона в новостях"]
    todo = ["ожидания и доверие совета в памяти", "запросы совету (больше тренеров, бюджет, база)",
            "баг: совет рекомендует одного тренера при свободном бюджете"]

    def read(self):
        raise NotDone("совет директоров не разобран")
