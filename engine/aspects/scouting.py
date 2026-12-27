"""Скаутинг: задания скаутам, отчёты, «честный» режим (видимое скаутами) против «полного» (память)."""
from . import _paths  # noqa: F401
from .base import Aspect, NotDone, TODO


class Scouting(Aspect):
    key, title, group, when = "scouting", "Скаутинг", "Трансферы", "неделя"
    status = {"read": TODO, "decide": TODO, "act": TODO}
    memory = ["меню клуба: «Scouting»; маскировка атрибутов включена в новой игре (masking true)"]
    todo = ["задания скаутам (страна/позиция)", "отчёты скаутов (оценка, рекомендация)",
            "честный режим: видимые атрибуты = как показывает игра с учётом знания скаута"]

    def read(self):
        raise NotDone("скаутинг не разобран")
