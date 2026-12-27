"""Моды и исправления багов (тестовая копия): экономика лиги, рейтинг лиги, лимиты, персонал, лиги."""
from . import _paths  # noqa: F401
from .base import Aspect, FOUND, TODO


class LeagueEconomy(Aspect):
    key, title, group, when = "mod_league_economy", "Мод: экономика лиги растёт с силой", "Мод", "сезон"
    status = {"read": FOUND, "decide": TODO, "act": TODO}
    memory = ["CLUB_FINANCE методы доходов (слоты 35–44); выручка у ворот 0x7641B0; клуб→клуб 0x7616A0"]
    todo = ["ТВ/призовые/спонсоры — какие слоты и кто вызывает (прогон к 01.04)", "коэффициент лиги k (70_mod/MODS.md M1)"]


class LeagueReputation(Aspect):
    key, title, group, when = "mod_league_reputation", "Мод: рейтинг лиги динамический", "Мод", "сезон"
    status = {"read": FOUND, "decide": TODO, "act": TODO}
    memory = ["кандидат COMP+0x6C (Высшая Беларуси 5, Англия 18, Испания 19)"]
    todo = ["кто читает/пишет поле (Ghidra)", "пересчёт по еврокубкам и сборной (MODS.md M2)",
            "вопрос пользователю: где видно"]


class ForeignLimit(Aspect):
    key, title, group, when = "mod_foreign_limit", "Мод: лимит легионеров", "Мод", "сезон"
    todo = ["правила турнира о легионерах в памяти COMP", "настраиваемый лимит"]


class StaffBugs(Aspect):
    key, title, group, when = "mod_staff_bugs", "Фикс: зарплаты персонала и «один тренер»", "Мод", "сезон"
    todo = ["проверка потолка зарплаты персонала ($110 vs $6 500)", "логика рекомендации совета по числу тренеров"]


class PlayableLeagues(Aspect):
    key, title, group, when = "mod_playable_leagues", "Мод: смена играбельных лиг в игре", "Мод", "сезон"
    memory = ["новая игра: правила наций rgrp/sltd (auto/new_game.py)"]
    todo = ["флаг «играбельна/просмотр» у лиги в памяти", "безопасная смена посреди игры"]
