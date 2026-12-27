"""Покупка игроков: кого искать (слабые позиции), поиск, оценка чужих игроков, предложение, переговоры."""
from . import _paths  # noqa: F401
from .base import Aspect, Decision, NotDone, READY, TODO

import rating as R


class TransfersBuy(Aspect):
    key, title, group, when = "transfers_buy", "Покупка игроков", "Трансферы", "неделя"
    status = {"read": TODO, "decide": READY, "act": TODO}
    scripts = ["engine/rating.py (сила по ролям — применима к любому игроку)"]
    memory = ["меню клуба: «Transfers», «Search», «Scouting»; игрок — «Add To Proposal»/«Make Offer» (не разобрано)",
              "все игроки базы — объекты ACTUAL_PLAYER (оценка rating.read_player работает для любого)"]
    todo = ["перебор игроков базы из памяти (фильтр: позиция, возраст, сила, цена)", "цена/оценка игрока, клуб, контракт",
            "экран предложения (TRANSFER_OFFER_SCREEN в обратную сторону): Fee, рассрочка, бонусы → Make Offer",
            "переговоры о личном контракте", "правило: усиливать слабейшие слоты в рамках трансферного бюджета"]

    def read(self):
        raise NotDone("поиск чужих игроков и цены ещё не написан")

    def decide(self, state):
        gd, pl = R.squad()
        xi, _ = R.pick_442(pl)
        weak = sorted(((R.SLOTS_442[i], p["scores"][R.SLOTS_442[i]], p["name"]) for i, p in enumerate(xi)),
                      key=lambda x: x[1])[:3]
        return [Decision(self.key, f"Искать усиление на {s}", f"сейчас {n} {v:.1f}", {"slot": s}, executable=False)
                for s, v, n in weak]
