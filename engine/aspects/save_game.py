"""Сохранение, загрузка, новая игра — только тестовая копия, настоящие сейвы защищены."""
from . import _paths  # noqa: F401
from .base import Aspect, READY, FOUND


class SaveGame(Aspect):
    key, title, group, when = "save_game", "Сохранение и новая игра", "Клуб", "неделя"
    status = {"read": READY, "decide": FOUND, "act": FOUND}
    scripts = ["auto/new_game.py (новая игра по конфигу)", "auto/advance.py load-last / handle_save_dialog",
               "PROTECTED — список настоящих сейвов, перезапись запрещена"]
    todo = ["сохранение по требованию через Options (сейчас только диалог на первом Continue)",
            "загрузка сейва по имени", "автосохранение раз в неделю в отдельный тестовый сейв"]
