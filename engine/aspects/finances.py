"""Финансы клуба: баланс, бюджеты, доходы/расходы по категориям (карта методов CLUB_FINANCE)."""
import struct

from . import _paths  # noqa: F401
from .base import Aspect, Decision, READY, FOUND, TODO

import fmmem as M
import rating as R

INCOME = {0x70: "выручка у ворот (слот 36)", 0x74: "слот 37", 0x78: "слот 38", 0x80: "слот 39", 0x84: "слот 40",
          0x88: "слот 41", 0x8C: "слот 42", 0x90: "слот 35", 0x94: "слот 43", 0x98: "слот 44"}
EXPENSE = {0x3C: "слот 25 (вероятно зарплаты)", 0x64: "расходы матча (слот 33)", 0x68: "слот 34"}


class Finances(Aspect):
    key, title, group, when = "finances", "Финансы", "Клуб", "ежедневно"
    status = {"read": READY, "decide": TODO, "act": TODO}
    scripts = ["engine/export_state.py (баланс, трансферный бюджет)"]
    memory = ["CLUB_FINANCE +0x04 баланс (£), +0x34 трансферный бюджет; методы доходов/расходов — слоты 24–44",
              "накопители периодов: +0x3C.. / +0xE4.. / +0x1C4..; выручка у ворот = 0x7641B0"]
    todo = ["какой слот — ТВ, призовые, спонсоры (прогон к 01.04)", "бюджет зарплат и его остаток",
            "решения: запросить у совета бюджет, распределить трансферы/зарплаты"]

    def read(self):
        club = R.ES.find_club("FC Baranovichi")
        cf = M.u32(club + 0x118)
        acc = lambda base, m: {name: struct.unpack("<i", M.mem(cf + base + off - 0x3C, 4))[0] for off, name in m.items()}
        return {"balance_gbp": struct.unpack("<i", M.mem(cf + 4, 4))[0],
                "transfer_budget_gbp": struct.unpack("<i", M.mem(cf + 0x34, 4))[0],
                "income_A": acc(0x3C, INCOME), "expense_A": acc(0x3C, EXPENSE)}

    def decide(self, state):
        return [Decision(self.key, "Показать финансы на пульте", "ежедневно", priority=95, executable=False)]
