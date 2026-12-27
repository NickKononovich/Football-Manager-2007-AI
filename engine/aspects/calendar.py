"""Календарь и соперники: ближайшие матчи, турниры, товарищеские, подготовка к сопернику."""
from . import _paths  # noqa: F401
from .base import Aspect, NotDone, FOUND, TODO


class Calendar(Aspect):
    key, title, group, when = "calendar", "Календарь и соперники", "Матч", "ежедневно"
    status = {"read": FOUND, "decide": TODO, "act": TODO}
    memory = ["текущая дата: 0x016325B4 (u16 день года, u16 год)",
              "экран игрока/клуба показывает «Next match: X, дата (in N days)»",
              "товарищеские: «Pick For Friendly» (меню клуба), «Arrange Friendly» в трансфере"]
    todo = ["расписание матчей из памяти (FIXTURE/COMP)", "сила соперника (rating по его составу)",
            "организация товарищеских матчей", "ротация по плотности календаря"]

    def read(self):
        raise NotDone("расписание матчей не найдено в памяти")
