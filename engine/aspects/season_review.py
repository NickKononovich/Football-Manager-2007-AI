"""Обучение движка: разбор матчей и сезона — удача или проблема, версионированные изменения параметров."""
from . import _paths  # noqa: F401
from .base import Aspect, NotDone, TODO


class SeasonReview(Aspect):
    key, title, group, when = "season_review", "Разбор и обучение движка", "Клуб", "месяц"
    status = {"read": TODO, "decide": TODO, "act": TODO}
    scripts = ["data/matches.jsonl (aspects/match_report)", "rating.py WEIGHTS_VERSION"]
    todo = ["серии результатов: xG/удары vs счёт — удача или проблема", "кто стабильно < 6.0 при высокой силе в роли → веса",
            "журнал версий параметров (что изменили, почему, эффект)", "отчёт на пульт «Разборы»"]

    def read(self):
        raise NotDone("нужна статистика матчей (aspects/match_report)")
