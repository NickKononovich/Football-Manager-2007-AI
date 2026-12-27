"""Тренировки: расписания команды, индивидуальные, нагрузка, тренеры по категориям (Q4, Q5)."""
from . import _paths  # noqa: F401
from .base import Aspect, Decision, NotDone, TODO


class Training(Aspect):
    key, title, group, when = "training", "Тренировки", "Игроки", "неделя"
    status = {"read": TODO, "decide": TODO, "act": TODO}
    memory = ["меню клуба: «Training - Senior», «Training - Youth» (боковое меню TEAM_SCREEN)",
              "игрок: раздел «Training → Overview» (PERSON_SCREEN)", "тренеры: характеристики Attacking/Defending/Fitness/…"]
    todo = ["экран тренировок: расписания, категории, интенсивность (события/поля)", "индивидуальные расписания игроков",
            "распределение тренеров по категориям", "формула роста атрибутов (тренеры, возраст, PA, решимость) — Q4",
            "правило: молодым — развитие под роль, основе — поддержание формы, перед матчем — лёгкая нагрузка"]

    def read(self):
        raise NotDone("экран тренировок не разобран")
