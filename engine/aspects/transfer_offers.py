"""Предложения за наших игроков (входящие): решение по вердикту игрока, отказ с причиной или принятие."""
from . import _paths  # noqa: F401
from .base import Aspect, Decision, READY, FOUND

import offers as O


class TransferOffers(Aspect):
    key, title, group, when = "transfer_offers", "Предложения за наших игроков", "Трансферы", "по событию"
    status = {"read": READY, "decide": READY, "act": READY}
    scripts = ["auto/offers.py", "auto/advance.py (вызывает offers.handle)"]
    memory = ["NEWS «Respond» (grsc) → TRANSFER_OFFER_SCREEN; Accept/Stall/Reject Proposal (fini)",
              "TRANSFER_REASON_DIALOG: причины setr/reas, инструкции rejn/reja/ralo/rala"]
    todo = ["ветка «принять» на реальном предложении не проверена", "встречное предложение (Fee +/−, рассрочка)",
            "правило порогов — по рыночной цене и замене в составе"]

    def read(self):
        return {"pending": bool(O.respond_button())}

    def decide(self, state):
        return [Decision(self.key, "Ответить на предложение", "предложение блокирует Continue", priority=15)] \
            if state["pending"] else []

    def act(self, d):
        return O.handle() is not None
