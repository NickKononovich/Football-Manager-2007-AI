"""Анализ матча и статистика: счёт, удары, владение, оценки игроков, события → отчёт и обучение движка."""
import json

from . import _paths  # noqa: F401
from ._paths import DATA
from .base import Aspect, Decision, NotDone, READY, FOUND, TODO

import match as MA


class MatchReport(Aspect):
    key, title, group, when = "match_report", "Анализ матча и статистика", "Матч", "после матча"
    status = {"read": READY, "decide": FOUND, "act": READY}
    scripts = ["engine/match_report.py before/after (разница сезонной статистики)", "auto/match.py snapshot()", "engine/rating.py season_stats()"]
    memory = ["классы: GAME_MATCH_STATS, MATCH_TEAM_STATS, GAME_MATCH_PLAYER_STATS, MATCH_PLAYER_STATS,",
              "MATCH_INCIDENT / MATCH_INCIDENT_LIST, MATCH_STATS_ARCHIVE(_ENTRY), MATCH_PLAYER_ACTION",
              "экран матч-центра: Match Stats, Player Ratings, Report (боковое меню)"]
    todo = ["поля MATCH_TEAM_STATS (удары, в створ, владение, угловые, фолы)",
            "оценки игроков за матч (GAME_MATCH_PLAYER_STATS)", "голы/передачи/карточки из MATCH_INCIDENT",
            "разбор: кто < 6.0, сравнение с силой по ролям, вывод для весов rating.py (журнал обучения)"]

    def read(self):
        b = MA.scoreboard()
        if not b:
            raise NotDone("нет табло матча")
        return {"home": b[0], "away": b[1], "hg": b[2], "ag": b[3], "clock": b[4]}

    def decide(self, state):
        return [Decision(self.key, "Записать отчёт матча", "после финального свистка", {"report": state}, priority=40)]

    def act(self, d):
        DATA.mkdir(exist_ok=True)
        with open(DATA / "matches.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(d.args["report"], ensure_ascii=False) + "\n")
        return True               # пока только счёт; статистика — todo
