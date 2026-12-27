"""Новости и входящие: что требует ответа (предложения, запросы игроков, совет, медиа)."""
from . import _paths  # noqa: F401
from .base import Aspect, Decision, FOUND, TODO

import fmui as U


class Inbox(Aspect):
    key, title, group, when = "inbox", "Новости и входящие", "Клуб", "ежедневно"
    status = {"read": FOUND, "decide": TODO, "act": FOUND}
    scripts = ["auto/offers.py respond_button()"]
    memory = ["NEWS_SCREEN; кнопка «Respond» (grsc) у новостей, требующих ответа; тексты — TEXT виджеты"]
    todo = ["список новостей из памяти (заголовок, тип, требует ответа)", "запросы игроков (контракт, игровое время)",
            "медиа-вопросы/пресс-конференции", "маршрутизация в аспекты (transfer_offers, contracts, board)"]

    def read(self):
        texts = [t[3] for t in U.screen_texts() if t[2] == "TEXT" and len(t[3]) > 30]
        return {"texts": texts[:10], "respond": any(b.get("text") == "Respond" for b in U.buttons(["ACTION_BUTTON"]))}

    def decide(self, state):
        return [Decision(self.key, "Есть новость, требующая ответа", "Respond на экране", priority=15,
                         executable=False)] if state["respond"] else []
