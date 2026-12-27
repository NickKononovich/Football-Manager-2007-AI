"""Тактика: схема, менталитет, установки команды и игроков. Цель пользователя — открытый атакующий футбол."""
from . import _paths  # noqa: F401
from .base import Aspect, Decision, NotDone, FOUND, TODO, READY

# Стиль «открытый атакующий футбол» — целевые установки (шкала FM2007 1..20, 20 = максимум)
ATTACKING_STYLE = {"Mentality": 15, "Creative Freedom": 15, "Passing Style": 12, "Tempo": 15, "Width": 15,
                   "Closing Down": 14, "Forward Runs": "Often", "Through Balls": "Often", "Run With Ball": "Mixed"}


class Tactics(Aspect):
    key, title, group, when = "tactics", "Тактика", "Матч", "день матча"
    status = {"read": READY, "decide": FOUND, "act": FOUND}
    memory = ["классы: TACTICS, TEAM_TACTICS, PLAYER_TACTICS, TACTIC_ROLES, TACTICAL_TEMPLATE, HUMAN_TACTICS_DATA",
              "TACTIC_SCREEN: «Instructions» — Mentality, Creative Freedom, Passing Style, Closing Down, Tackling,",
              "Forward Runs, Run With Ball, Long Shots, Through Balls, Cross Ball/From/Aim, Swap Position, Marking,",
              "Free Role, Hold Up Ball; ползунки SLIDER_HORIZONTAL (TEAM/PLAYER_INSTRUCTIONS_PANEL)",
              "схема — «Positions (4-4-2)», popup «Tactics» (загрузить/сохранить)"]
    scripts = ["auto/tactics.py show/set/attacking/map", "auto/probe_session.py"]
    todo = ["сверить порядок 9 полей +0x5EC..+0x5F4 (tactics.py map) — найден только Mentality +0x5ED",
            "открыть Team Instructions без клика (событие меню Instructions)",
            "смена схемы (TACTICAL_TEMPLATE)", "правило: схема под состав (сила по ролям) и соперника",
            "установки по ходу матча (менталитет по счёту/минуте)"]

    def read(self):
        raise NotDone("установки тактики ещё не читаются из памяти")

    def decide(self, state):
        return [Decision(self.key, "Атакующие установки команды", "цель: открытый атакующий футбол",
                         {"style": ATTACKING_STYLE}, executable=False)]
