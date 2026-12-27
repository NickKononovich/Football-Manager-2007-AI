"""Каркас аспекта игры: прочитать → решить → сделать. Детерминированно, без ИИ.

Каждый аспект (состав, тактика, трансферы, тренировки, …) — подкласс Aspect в своём модуле:
  read()          -> dict      состояние из памяти игры (только чтение, через fmmem/fmui)
  decide(state)   -> [Decision] решения движка с причиной (правила, без ИИ)
  act(decision)   -> bool      выполнить решение через API игры (fmui/хук), проверить по данным
Статус каждой части: READY (готово, проверено по данным игры), FOUND (код/элемент игры найден, скрипт не
дописан), TODO (не исследовано). Незаполненная часть бросает NotDone — оркестратор пишет это в журнал
и идёт дальше, ничего не ломая.

Пример заполнения новой части: см. aspects/lineup.py (всё READY) и aspects/tactics.py (всё TODO).
"""
from dataclasses import dataclass, field
from typing import Any

READY, FOUND, TODO = "готово", "найдено", "нет"


class NotDone(Exception):
    """Часть аспекта ещё не написана (не ошибка игры)."""


@dataclass
class Decision:
    aspect: str
    action: str                 # что сделать, например «Отклонить предложение»
    why: str                    # причина — показывается в журнале и на пульте
    args: dict = field(default_factory=dict)
    priority: int = 50          # меньше — раньше
    executable: bool = True     # False — только рекомендация (act ещё не написан)


class Aspect:
    key = "base"                # имя модуля
    title = "Аспект"
    group = "Клуб"              # раздел пульта: Игроки / Матч / Персонал / Клуб / Мод
    when = "ежедневно"          # когда оркестратор вызывает: ежедневно / день матча / матч / неделя / месяц / сезон / по событию
    status = {"read": TODO, "decide": TODO, "act": TODO}
    memory = []                 # что известно в памяти игры (ссылки на MEMORY_MAP)
    todo = []                   # что ещё найти/написать
    scripts = []                # рабочие скрипты, на которые опирается аспект

    def read(self) -> dict:
        raise NotDone(f"{self.title}: чтение не написано")

    def decide(self, state: dict) -> list:
        raise NotDone(f"{self.title}: правила решений не написаны")

    def act(self, d: Decision) -> bool:
        raise NotDone(f"{self.title}: действие «{d.action}» через API не написано")

    def describe(self) -> dict:
        return {"key": self.key, "title": self.title, "group": self.group, "when": self.when,
                "status": dict(self.status), "memory": list(self.memory), "todo": list(self.todo),
                "scripts": list(self.scripts)}


def log(kind, text, detail=""):
    """Запись в общий журнал событий пульта."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "fmhook"))
    import fmapi
    fmapi.log({"type": kind, "text": text, "detail": detail})


def to_dict(d: Any) -> dict:
    return d.__dict__ if isinstance(d, Decision) else dict(d)
