"""Доступность игроков: травмы, дисквалификации, физсостояние, международные сборы.

Без этого состав движка может включить недоступного: 21.03.2006 прогон упал на
«Sergey Novikov is injured, and is unavailable for this match».
"""
from . import _paths  # noqa: F401
from .base import Aspect, Decision, NotDone, TODO, FOUND, READY


class Availability(Aspect):
    key, title, group, when = "availability", "Доступность (травмы, дисквалификации)", "Игроки", "ежедневно"
    status = {"read": READY, "decide": READY, "act": READY}
    memory = ["MATCH_INJURY: записи 0x14 байт [vptr][vptr][id игрока]… (MEMORY_MAP «Замена»)",
              "в матче: GAME_MATCH_PLAYER кандидаты травмы +0x98 / +0xAC",
              "игра сама сообщает: OK_DIALOG «X is injured, and is unavailable for this match»"]
    scripts = ["auto/lineup.py unavailable()", "auto/advance.py match_day (исключение и пересборка)"]
    todo = ["знать травмы заранее (новости Injuries, Fixture Details «X out (…)»)", "поле травмы у ACTUAL_PLAYER/PERSON (дней до выздоровления)", "дисквалификации (карточки)",
            "физсостояние (Con %) — экран состава показывает", "решение: исключать из состава, не продавать дёшево"]

    def read(self):
        raise NotDone("травмы игрока вне матча ещё не найдены в памяти")

    def decide(self, state):
        return [Decision(self.key, "Исключить недоступных из состава", "травма/дисквалификация",
                         {"players": state.get("unavailable", [])}, priority=10, executable=False)]
