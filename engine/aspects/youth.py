"""Молодёжь и резерв: дубль (Baranovichi Res.), молодёжный набор, перевод между командами."""
from . import _paths  # noqa: F401
from .base import Aspect, NotDone, FOUND, TODO


class Youth(Aspect):
    key, title, group, when = "youth", "Молодёжь и резерв", "Игроки", "месяц"
    status = {"read": FOUND, "decide": TODO, "act": TODO}
    memory = ["CLUB+0x68 — команды клуба (основа, резерв); TEAM.players +0x90", "боковое меню «Baranovichi Res.»"]
    todo = ["состав резерва и молодёжи", "перевод игроков основа ↔ резерв", "ежегодный молодёжный набор",
            "правило: 15–17-летние с большим PA — практика в резерве/аренда"]

    def read(self):
        raise NotDone("резерв/молодёжь не читаются")
