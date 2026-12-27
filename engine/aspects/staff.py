"""Персонал: состав, характеристики, найм/увольнение, зарплаты, роли (тренеры, скауты, физио)."""
import struct

from . import _paths  # noqa: F401
from .base import Aspect, Decision, READY, FOUND, TODO

import fmmem as M
import manager as MG
import rating as R

STAFF_ATTR_NAMES = ["Coaching Goalkeepers", "Working With Youngsters", "Man Management", "Attacking", "Defending",
                    "Fitness", "Mental", "Technical", "Tactical", "Tactical Knowledge", "Adaptability", "Determination",
                    "Judging Player Ability", "Judging Player Potential", "Level of Discipline", "Motivating",
                    "Physiotherapy"]


class Staff(Aspect):
    key, title, group, when = "staff", "Персонал", "Персонал", "неделя"
    status = {"read": READY, "decide": TODO, "act": TODO}
    scripts = ["engine/manager.py staff()"]
    memory = ["ACTUAL_NON_PLAYER +0x2C NON_PLAYING_DATA, +0x60/+0x64 имя, +0xA8 TEAM (скан указателей на TEAM)",
              "названия характеристик 0..16 — функция 0xA878A0 (порядок хранения ≠ индекс)"]
    todo = ["сопоставить байты NON_PLAYING_DATA с названиями (экран персонала)", "должность (job) сотрудника",
            "найм: поиск персонала, контракт", "баг потолка зарплат персонала", "баг «совет рекомендует одного тренера»"]

    def read(self):
        club = R.ES.find_club("FC Baranovichi")
        team = struct.unpack("<I", M.mem(M.u32(club + 0x68), 4))[0]
        return {"staff": MG.staff(team)}

    def decide(self, state):
        n = len(state["staff"])
        return [Decision(self.key, "Нанять тренеров под слабые места", f"сейчас {n} сотрудников", executable=False)]
