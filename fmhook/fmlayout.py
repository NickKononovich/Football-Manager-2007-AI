"""Раскладка структур FM2007 v7.2.1 в памяти (найдено 14.12.2026, см. 70_mod/MEMORY_MAP.md).

Атрибуты PLAYING_DATA хранятся байтами по шкале 1..100; на экране = round(v / 5).
Проверено на 3 игроках (Свирков GK, Беспанский, Чудук) по всем 47 видимым атрибутам.
"""

# PLAYING_DATA: смещение от начала объекта
POSITIONS_OFF = 0x1C   # 24 байта 1..20
# Первые 12: 9 ролей + 3 стороны. Проверено на экране состава (Воронов «SW, D C», Страх «D RC, WB R»,
# Беспанский «WB/AM R», Чудук «ST», Свирков «GK»). Вторые 12 — назначение неизвестно.
ROLES = ["GK", "SW", "D", "DM", "M", "AM", "ST", "WB", "FR"]
SIDES = ["R", "L", "C"]
POSITION_NAMES = ROLES + SIDES + [f"b{i}" for i in range(12)]


def positions_text(pos, threshold=15):
    """Как в игре: роли с рейтингом >= порога + стороны, например «D RC»."""
    roles = [ROLES[i] for i in range(9) if pos[i] >= threshold]
    sides = "".join(SIDES[i] for i in range(3) if pos[9 + i] >= threshold)
    out = []
    for r in roles:
        out.append(r if r in ("GK", "SW", "FR") or not sides else f"{r} {sides}")
    return ", ".join(out)

ATTR = {
    # технические
    "Crossing": 0x35, "Dribbling": 0x36, "Finishing": 0x37, "Heading": 0x38, "LongShots": 0x39,
    "Marking": 0x3A, "OffTheBall": 0x3B, "Passing": 0x3C, "PenaltyTaking": 0x3D, "Tackling": 0x3E,
    "Creativity": 0x3F, "FirstTouch": 0x4B, "Technique": 0x4C, "Corners": 0x50, "LongThrows": 0x53,
    "FreeKicks": 0x58,
    # вратарские
    "Handling": 0x40, "AerialAbility": 0x41, "CommandOfArea": 0x42, "Communication": 0x43,
    "Kicking": 0x44, "Throwing": 0x45, "OneOnOnes": 0x48, "Reflexes": 0x4A, "Eccentricity": 0x54,
    "RushingOut": 0x55, "TendencyToPunch": 0x56,
    # ментальные
    "Anticipation": 0x46, "Decisions": 0x47, "Positioning": 0x49, "Flair": 0x4F, "Teamwork": 0x51,
    "WorkRate": 0x52, "Influence": 0x5D, "Bravery": 0x60, "Aggression": 0x62, "Determination": 0x68,
    "Composure": 0x69, "Concentration": 0x6A,
    # физические
    "Acceleration": 0x57, "Strength": 0x59, "Stamina": 0x5A, "Pace": 0x5B, "Jumping": 0x5C,
    "Balance": 0x5F, "Agility": 0x63, "NaturalFitness": 0x67,
}
# скрытые и служебные (по порядку полей FM; на экране не показываются числами)
HIDDEN = {
    "LeftFoot": 0x4D, "RightFoot": 0x4E,            # подтверждено: Right Only -> R 100, L 28
    "Dirtiness": 0x5E, "Consistency": 0x61, "ImportantMatches": 0x64,
    "InjuryProneness": 0x65, "Versatility": 0x66,   # гипотеза по порядку полей, проверить
}


def inner(v):
    """Внутреннее значение навыка 1..100. Байт со знаком: у забытых навыков он уходит ниже нуля (255 = −1).
    21.12.2026: Гицелев «первое касание 51 из 20», Митсевич «опека 51», Сорочинский «обводка 51» — худший навык считался лучшим."""
    return max(1, min(100, v - 256 if v > 127 else v))


def shown(v):
    """Значение 1..20, как его показывает игра."""
    return max(1, int(inner(v) / 5 + 0.5))


# Объекты
CLUB = {
    "id": 0x14, "index": 0x18,
    "name_long": 0x20, "name_short": 0x30, "name_alt": 0x40,   # STRING
    "kit_colors": 0x4C,          # массив ARGB (3)
    "teams": 0x64,               # массив TEAM* (основа, резерв)
    "nation": 0xDC,              # NATION*
    "num_f0": 0xF0, "num_f4": 0xF4, "num_f8": 0xF8,   # 5229 / 3500 / 11000 у Барановичей: репутация? посещаемость? вместимость? — проверить
    "finance": 0x118,            # CLUB_FINANCE*
}
TEAM = {
    "club": 0x38, "comp": 0x54, "stadium": 0x68, "manager": 0x70,   # HUMAN_NON_PLAYER у нашей команды
    "players": 0x90,             # [vptr][ACTUAL_PLAYER**][count][cap]
    "staff": 0xA0,               # [vptr][ACTUAL_NON_PLAYER**][count]
}
PLAYER = {                       # смещения от указателя из TEAM.players
    "form": 0x34,                # 15.12: НЕ форма (там байты указателя); мораль — "morale"
    "morale": 0x48,              # 15.12: мораль 1..20 (vfunc+0x1BC = 0x58C4D0; свойство Pmor): ≥19 Superb, 16–18 Very Good, 13–15 Good, 9–12 Okay, 5–8 Poor, ≤4 Very Poor
    "team": 0x38, "stats": 0x58, "playing_data": 0xB4,
    "value_gbp": 0x24,           # 14.12: стоимость, £ (экран: ×1.9 в $, округление; Беспанский 2941 → $6,000), геттер vfunc+0x20 = 0x7F9E20
    "first_name": 0x100, "last_name": 0x104,   # PERSON_NAME*, строка в +0x1C
    "dob": 0x11C,                # DATE: u16 день года, u16 год
    "birth_city": 0x120, "nation": 0x128,
}

# Деньги внутри игры — в фунтах (GBP). Экран показывает в валюте из настроек (у нас $) по курсу.
# 1.9 получено сверкой: баланс £426 430 -> $810 216, бюджет £36 023 -> $68 443. Где хранится курс — не найдено.
GBP_TO_DISPLAY = 1.9
CLUB_FINANCE = {"club": 0x08, "balance_gbp": 0x04, "transfer_budget_season_gbp": 0x34}

# LEAGUE_STAGE: +0x18 COMP*, +0x1C строки таблицы, +0x20 число команд. Строка 0x50 байт:
# +0x00 TEAM*, +0x04 место-1, блоки «всего» +0x14, «дома» +0x24, «в гостях» +0x34:
# [u8 игры][u8 игры][u8 В][u8 Н][u8 П][u8 0][u16 забито][u16 пропущено][u16 очки]
LEAGUE_STAGE = {"comp": 0x18, "rows": 0x1C, "count": 0x20}
TABLE_ROW_SIZE = 0x50
TABLE_BLOCKS = {"total": 0x14, "home": 0x24, "away": 0x34}
