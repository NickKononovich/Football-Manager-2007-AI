"""Разговор с командой: до матча, в перерыве, после — общий и индивидуальный."""
from . import _paths  # noqa: F401
from .base import Aspect, Decision, NotDone, FOUND, TODO


TALKS = {1: "None", 2: "Show your anger at the team", 3: "Show your disappointment at the performance",
         4: "Declare yourself pleased", 5: "Tell the squad you are thrilled"}


class TeamTalk(Aspect):
    key, title, group, when = "team_talk", "Разговор с командой", "Матч", "матч"
    status = {"read": FOUND, "decide": FOUND, "act": FOUND}
    memory = ["TACTIC_SCREEN → Team Talk: POPUP «Set Overall Team Talk» (событие cttt) — пункты TALKS",
              "у каждого игрока свой выпадающий «Team (None)»; «Confirm» (cocc) применяет",
              "мораль игроков — колонка Morale (Very Poor … Superb)"]
    todo = ["выбор пункта popup через fmui.choose(popup, text) и Confirm", "чтение морали из памяти",
            "правило: по счёту и ожиданиям (фаворит/аутсайдер), по морали",
            "проверка эффекта на мораль (до/после)"]

    def decide(self, state):
        score = state.get("score_diff", 0)
        talk = 5 if score >= 2 else 4 if score >= 1 else 3 if score <= -1 else 1
        return [Decision(self.key, f"Разговор: {TALKS[talk]}", f"разница в счёте {score}", {"talk": talk},
                         executable=False)]

    def read(self):
        raise NotDone("мораль и экран разговора ещё не читаются")
