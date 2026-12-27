"""Оценка игроков: сила по ролям, потенциал, статистика состава — без ИИ, детерминированно.

  python -I rating.py                    — таблица состава (сила в лучшей роли, CA/PA, потенциал, позиции)
  python -I rating.py --mode fair        — «честный» режим: без CA/PA из памяти, только видимое на экране
  python -I rating.py --xi               — выбрать 4-4-2 и записать auto/lineup_current.json (решение движка)
  python -I rating.py --player Svirkov   — разбор одного игрока: все роли, вклад каждой характеристики

Пишет data/ratings.json (для пульта). Версия весов — WEIGHTS_VERSION: при изменении весов повышать.

Модель v1 (14.12.2026):
  сила(роль) = Σ w·attr / Σ w   (attr — как на экране, 1..20), × знание позиции (рейтинг позиции/20, мин. по роли и стороне)
  Веса — «ключевые характеристики» ролей FM2007 (вес 3 главные, 2 важные, 1 полезные). Следующий шаг —
  уточнить веса по формулам матчевого движка (Ghidra) и по результатам матчей (журнал обучения).
  Потенциал: полный режим — PA (1..200) из памяти; честный — прогноз по возрасту, решимости и текущей силе.
CA/PA: указатель из TEAM.players + 0x14 / +0x16 (short) — найдено 14.12.2026 по диапазонам (CA ≤ PA ≤ 200
у всех 18 игроков); сверить с внешним источником (Genie Scout/редактор) — см. QUESTIONS.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
sys.path.insert(0, str(HERE))
import fmmem as M  # noqa: E402
import export_state as ES  # noqa: E402

DATA = HERE.parent / "data"
WEIGHTS_VERSION = "v2.0-2026-12-21-engine"  # + физсостояние/мораль в выборе XI
CA_OFF, PA_OFF = 0x14, 0x16

W3, W2, W1 = 3, 2, 1
WEIGHTS = {
    "GK": {"Handling": W3, "Reflexes": W3, "OneOnOnes": W3, "Positioning": W2, "AerialAbility": W2,
           "CommandOfArea": W2, "Communication": W1, "Kicking": W1, "Concentration": W2, "Decisions": W1,
           "Agility": W2, "Anticipation": W1, "RushingOut": W1},
    "DC": {"Marking": W3, "Tackling": W3, "Heading": W3, "Positioning": W3, "Strength": W2, "Jumping": W2,
           "Anticipation": W2, "Concentration": W2, "Decisions": W2, "Bravery": W1, "Pace": W1, "Composure": W1},
    "DLR": {"Tackling": W3, "Marking": W2, "Positioning": W2, "Pace": W3, "Acceleration": W2, "Stamina": W2,
            "Crossing": W2, "WorkRate": W2, "Anticipation": W1, "Decisions": W1, "Dribbling": W1, "Teamwork": W1},
    "DMC": {"Tackling": W3, "Marking": W2, "Positioning": W3, "Passing": W2, "Anticipation": W2, "Decisions": W2,
            "Teamwork": W2, "WorkRate": W2, "Stamina": W1, "Strength": W1, "Concentration": W1},
    "MC": {"Passing": W3, "Decisions": W3, "Creativity": W2, "Teamwork": W2, "WorkRate": W2, "Stamina": W2,
           "Technique": W2, "FirstTouch": W2, "Anticipation": W1, "Tackling": W1, "LongShots": W1, "OffTheBall": W1},
    "MLR": {"Crossing": W3, "Dribbling": W3, "Pace": W3, "Acceleration": W2, "Stamina": W2, "Technique": W2,
            "Passing": W1, "WorkRate": W2, "OffTheBall": W1, "Flair": W1, "Agility": W1},
    "AMC": {"Creativity": W3, "Passing": W3, "Technique": W2, "FirstTouch": W2, "Dribbling": W2, "OffTheBall": W2,
            "Decisions": W2, "Flair": W2, "LongShots": W1, "Composure": W1, "Finishing": W1},
    "FC": {"Finishing": W3, "OffTheBall": W3, "Composure": W3, "FirstTouch": W2, "Pace": W2, "Acceleration": W2,
           "Anticipation": W2, "Heading": W1, "Strength": W1, "Dribbling": W1, "Technique": W1},
}
# роль движка -> (роли FM в позиции, стороны): знание позиции = min(лучшая роль, лучшая сторона)
ROLE_POS = {
    "GK": (["GK"], None), "DC": (["D", "SW"], "C"), "DL": (["D", "WB"], "L"), "DR": (["D", "WB"], "R"),
    "DMC": (["DM"], "C"), "MC": (["M"], "C"), "ML": (["M", "WB", "AM"], "L"), "MR": (["M", "WB", "AM"], "R"),
    "AMC": (["AM"], "C"), "FC": (["ST"], "C"),
}
ROLE_WEIGHTS = {"GK": "GK", "DC": "DC", "DL": "DLR", "DR": "DLR", "DMC": "DMC", "MC": "MC", "ML": "MLR",
                "MR": "MLR", "AMC": "AMC", "FC": "FC"}
SLOTS_442 = ["GK", "DR", "DL", "DC", "DC", "MR", "ML", "MC", "MC", "FC", "FC"]   # порядок слотов игры
FM_ROLES = ["GK", "SW", "D", "DM", "M", "AM", "ST", "WB", "FR"]
FM_SIDES = ["R", "L", "C"]


CELL = {"DL": 12, "DC": 13, "DR": 14, "DMC": 15, "ML": 16, "MC": 17, "MR": 18, "AML": 19, "AMC": 20, "AMR": 21, "FC": 22, "WBL": 23, "WBR": 24}
# 06.07.2007, код игры 0xA07820 (оценка места 0..200) и 0xA3F490 (штраф): место берёт лучшее из своей клетки и соседних минус поправка
NEIGHBOUR = {"DL": [(2, 12)], "DR": [(2, 12)], "DC": [(12, 10), (14, 10), (2, 12)], "DMC": [(17, 5), (3, 5)],
             "ML": [(23, 10), (19, 2), (4, 12)], "MR": [(24, 10), (21, 2), (4, 12)],
             "MC": [(16, 10), (18, 10), (20, 10), (15, 5), (4, 12)], "AMC": [(19, 5), (21, 5), (17, 10), (5, 12)], "FC": []}
VERSATILITY = 10          # универсальность (скрытая, 1..20), если её не прочитали


def cell(pos_raw, role):
    """Оценка места 1..20 так, как её берёт матч: вингер атаки (AML 20) на месте ML — 18, опорник в центре полузащиты — 15."""
    return max([pos_raw[CELL[role]]] + [pos_raw[k] - minus for k, minus in NEIGHBOUR.get(role, [])] + [1])


def place_factor(pos_raw, role, versatility=VERSATILITY):
    """Доля силы на этом месте. Игра снимает почти с каждого навыка (200 − 10·оценка)·2 / (универсальность + 10) пунктов из 100; средний навык
    у наших около 55: 18 из 20 → 0,96, 14 → 0,89, 10 → 0,82, 1 → 0,65."""
    return max(0.4, 1 - (200 - 10 * cell(pos_raw, role)) * 2 / (versatility + 10) / 55)


def familiarity(pos_raw, role):
    """Знание места 0.05..1. 03.07.2007: PLAYING_DATA +0x28 — точные оценки по 13 клеткам поля; ими пользуется сама игра, туда же
    пишет обучение (NEW_POSITION_MASK +8). Раньше считали «роль × сторона» по первым 12 байтам и девять месяцев не видели, что Котюк,
    Хлебосолов и Ярюхин учатся."""
    if len(pos_raw) >= 25 and role != "GK":
        return cell(pos_raw, role) / 20.0
    roles, side = ROLE_POS[role]
    if role in ("DL", "DR"):
        # 15.12 (вопрос пользователя про Страха): слот 4-4-2, не. Беспанский (WB R 20, D 10) получал
        # полное знание DR наравне со Страхом (D R 20). Вингбек на месте защитника — 3/4 знания.
        r = max(pos_raw[FM_ROLES.index("D")], int(pos_raw[FM_ROLES.index("WB")] * 0.75))
    elif role in ("ML", "MR"):                       # вингбек в полузащите — тоже 3/4 (Котюк WB L ≠ M L)
        r = max(max(pos_raw[FM_ROLES.index(x)] for x in ("M", "AM")), int(pos_raw[FM_ROLES.index("WB")] * 0.75))
    else:
        r = max(pos_raw[FM_ROLES.index(x)] for x in roles)
    if side:
        r = min(r, pos_raw[9 + FM_SIDES.index(side)])
    return max(r, 1) / 20.0


_ENGINE_W = {}


def role_skill(attrs, role):
    """Взвешенное среднее ключевых характеристик роли. 14.12: значения вне 1..20 — мусор в записи (у полевого Новикова
    CommandOfArea = 51 → он «лучший вратарь») → не учитываются."""
    # 21.12.2026 (пользователь): веса из кода игры — role_weights.py
    # (действия роли в наших матчах × вклад навыка в действие по формулам полного движка). На наших 21 паре игрок-роль: корреляция со
    # средней оценкой 0,33 против 0,24 у прежних весов «на глаз». Нет файла — прежние веса
    ew = _ENGINE_W.get("w")
    if ew is None:
        try:
            import role_weights
            ew = _ENGINE_W["w"] = role_weights.weights()
        except Exception:
            ew = _ENGINE_W["w"] = {}
    src = ew.get(role) or WEIGHTS[ROLE_WEIGHTS[role]]
    w = {k: v for k, v in src.items() if 0 < attrs.get(k, 0) <= 20}
    return sum(attrs[k] * v for k, v in w.items()) / sum(w.values()) if w else 0.0


def role_score(p, role):
    """Сила в роли по шкале 1..20 с учётом знания позиции (вне позиции — штраф до 50%)."""
    fam = familiarity(p["position_raw"], role)
    if role == "GK":                    # 14.12: вратарём — только знающий позицию (полевой в воротах ≈ 0)
        return role_skill(p["attrs"], role) * fam
    if len(p["position_raw"]) >= 25:
        return role_skill(p["attrs"], role) * place_factor(p["position_raw"], role, (p.get("hidden") or {}).get("Versatility") or VERSATILITY)
    return role_skill(p["attrs"], role) * (0.5 + 0.5 * fam)


FIT_W = 0.4          # 19.12.2026: доля оценки по навыкам позиции в силе игрока (остальное — CA игры × знание позиции)


# 23.06.2007: вратарь по формуле самой игры (data/probe/action_attr_table.json: 0xA96CB0, 0xA8CB10, 0xA933F0, 0xAD4F60) — сейв 0,6, один на один 0,2,
# выходы 0,2. Проверка (data/probe/gk_check.py, 22 вратаря, 208 ударов в створ): треть лучших по формуле пропускает 0,31 гола на удар в створ,
# по уровню CA — 0,36 (в верхней трети был Бодден, 112: ловкость 8 — ему забивали 16 из 37). Шкала — как у прежней оценки по 4 479 вратарям мира
GK_ACT = {"keeper_save": {"Reflexes": 0.45, "Agility": 0.25, "Handling": 0.15, "Decisions": 0.04, "Jumping": 0.04, "Positioning": 0.04, "AerialAbility": 0.03}, "keeper_one_on_one": {"Reflexes": 0.22, "OneOnOnes": 0.2, "Agility": 0.15, "RushingOut": 0.15, "Decisions": 0.1, "Handling": 0.08, "Eccentricity": 0.04, "CommandOfArea": 0.03, "Positioning": 0.03}, "keeper_aerial_claim": {"CommandOfArea": 0.25, "AerialAbility": 0.2, "Handling": 0.2, "Agility": 0.1, "Jumping": 0.08, "Reflexes": 0.07, "RushingOut": 0.05, "Decisions": 0.03, "Eccentricity": 0.02}}
GK_MIX, GK_SCALE, GK_W = (0.6, 0.2, 0.2), (0.942, -1.51), 0.8


def gk_formula(attrs):
    """Сила вратаря по действиям игры, в шкале ca_score."""
    c = sum(m * sum(x * (attrs.get(k) or 10) for k, x in GK_ACT[n].items()) / sum(GK_ACT[n].values()) for m, n in zip(GK_MIX, GK_ACT))
    return GK_SCALE[0] * c + GK_SCALE[1]


# 17.05.2011 (probe/fc_goals.py: 249 наших матчей, 750 выходов 175 нападающих): при равном уровне +1 Finishing = +0,031 ± 0,013 гола за 90′ — как 3,7 пункта
# CA (0,29 балла силы); по миру (attr_effect) Finishing тоже среди первых у форвардов. В балле он весил 0,024. Берём треть измеренного: точность замера
# 2,3 ошибки, и голы — не вся польза форварда. Обычный Finishing для уровня — по 11 401 нападающему мира
FIN_W, FIN_MAX = 0.1, 0.5
FIN_K, FIN_B = 0.0608, 5.52


def finishing_bonus(p, role):
    """Прибавка к силе нападающего за удар точнее обычного для его уровня (и убавка — за худший)."""
    fin = (p.get("attrs") or {}).get("Finishing") or 0
    if role != "FC" or not 0 < fin <= 20 or not p.get("ca"):
        return 0.0
    return max(-FIN_MAX, min(FIN_MAX, FIN_W * (fin - FIN_K * p["ca"] - FIN_B))) * familiarity(p["position_raw"], "FC")


def ca_score(p, role):
    """19.12.2026 (пользователь):
    сила = (1 − FIT_W) · CA×позиция + FIT_W · навыки роли×позиция. Проверка на основах лиги: по навыкам мы 14,65, БАТЭ 13,45 —
    порядок клубов тот же, что по CA, но внутри состава видно, кто играет «не своими» навыками (Перич 15,7 → 14,5)."""
    base = ca_only(p, role)
    if role == "GK" and base > 0 and p.get("attrs"):
        return (1 - GK_W) * base + GK_W * gk_formula(p["attrs"])
    try:
        fit = role_score(p, role)
    except Exception:
        return base
    # 06.02.2012 (к «Роме» без заявленного DR): на совсем чужом месте (< 10 из 20) CA говорит о другой позиции, и его резали наугад вдвое → DR ставили
    # Евневичу (87) вместо Мартинеса (148). Игра снимает только place_factor (0xA3F490), а чего не умеет — уже видно в навыках роли: берём их
    if role != "GK" and fit and len(p["position_raw"]) >= 25 and familiarity(p["position_raw"], role) < 0.5:
        k = place_factor(p["position_raw"], role, (p.get("hidden") or {}).get("Versatility") or VERSATILITY)
        return min(fit, (p.get("ca") or 0) / 10.0 * k) + finishing_bonus(p, role)
    return (1 - FIT_W) * base + FIT_W * fit + finishing_bonus(p, role) if fit else base


def ca_only(p, role):
    """15.12 (работа над ошибками): сила для выбора СОСТАВА — CA игры (её собственная оценка способностей; по CA мы 7-е
    в лиге = прогноз игры, а по role_score — 14-е, модель весов врёт) × знание позиции. Шкала CA/10 (≈ 4..20).
    Вратарь — только знающий позицию; полевой вне позиции теряет до 70%."""
    fam = familiarity(p["position_raw"], role)
    ca = (p.get("ca") or 0) / 10.0
    if role == "GK":
        return ca * fam
    if len(p["position_raw"]) >= 25:
        k = place_factor(p["position_raw"], role, (p.get("hidden") or {}).get("Versatility") or VERSATILITY)
        # CA посчитан для своей позиции: на дальнем месте (оценка < 10) мешает ещё и набор навыков, формула игры этого не видит
        return ca * (k if fam >= 0.5 else k * (0.5 + fam))
    return ca * (0.3 + 0.7 * fam)


def fair_potential(p, best):
    """Честный прогноз потолка (1..20) без PA: молодые растут, решимость ускоряет, после 29 — спад."""
    age = p["age"] or 25
    det = p["attrs"]["Determination"]
    grow = {15: 5, 16: 4.5, 17: 4, 18: 3.5, 19: 3, 20: 2.5, 21: 2, 22: 1.5, 23: 1, 24: 0.5}.get(age, 0 if age < 30 else -1)
    return round(min(20.0, best + grow * (0.6 + 0.4 * det / 20)), 1)


def season_stats(ptr):
    """Сезонная статистика игрока: указатель +0x58 → PLAYER_STATS_INFO, в нём несколько PLAYER_STATS (short-поля
    +0xC старты, +0xE выходы на замену, +0x10 голы, +0x40 сумма оценок).
    Найдено 14.12.2026 (уточнено 01.05.2006 игры): INFO+0x10 — товарищеские, +0x14 — лига, +0x24 — все официальные
    (у Чудука 6/2/2). Итог = товарищеские + официальные. Раньше читались только товарищеские → отчёты матчей лиги пустые."""
    info = M.u32(ptr + 0x58)
    if not info:
        return {}

    def one(off):
        st = M.u32(info + off)
        if not st or M.rtti(st) != ".?AVPLAYER_STATS@@":
            return (0, 0, 0, 0)
        r = M.mem(st, 0x44)
        return tuple(struct.unpack_from("<h", r, o)[0] for o in (0xC, 0xE, 0x10, 0x40))

    fr, lg, comp = one(0x10), one(0x14), one(0x24)
    starts, subs, goals, rsum = (fr[i] + comp[i] for i in range(4))
    games = starts + subs
    return {"starts": starts, "subs": subs, "goals": goals, "rating_sum": rsum,
            "avg_rating": round(rsum / games, 2) if games else None,
            "league": {"games": lg[0] + lg[1], "goals": lg[2], "avg": round(lg[3] / (lg[0] + lg[1]), 2) if lg[0] + lg[1] else None},
            "friendly": {"games": fr[0] + fr[1], "goals": fr[2]}}


_SQUAD = {}


def unavailable():
    """Недоступные из data/unavailable.json — на сегодня. 24.07.2010 (Neman 0:1): 25 незаявленных в ЛЧ лежали в файле до новой заявки, и в матчах
    лиги их не видели оценка нашей силы, поиск слабых мест и разбор матча. «Не заявлен» действует только в день матча того же турнира."""
    try:
        book = json.load(open(HERE.parent / "data" / "unavailable.json", encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    away = lambda v: v[0] if isinstance(v, list) else v
    if not any(away(v) == "не заявлен на турнир" for v in book.values()):
        return book
    import fixtures
    gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
    now = {x["comp"] for x in fixtures.fixtures() if x["date"] == gd}
    ok = lambda v: v[2] in now if isinstance(v, list) and len(v) > 2 else not isinstance(v, list) or v[1] == gd
    return {n: v for n, v in book.items() if away(v) != "не заявлен на турнир" or ok(v)}


# 09.07.2010: Колбик на день уехал сыграть за дубль — поиск усиления увидел в основе одного вратаря, счёл это дырой и подписал пятого
# (Гыржоабэ, $4 050 в месяц до 2014 года). Пока флаг включён (обновление движка: покупки, контракты, планы), гости дубля — игроки основы.
VISITS = {"on": False}


def visiting():
    """Имена игроков основы, отданных дублю на один матч (reserves.visit)."""
    try:
        return set(json.load(open(HERE.parent / "data" / "reserve_visit.json", encoding="utf-8")).get("names") or [])
    except (OSError, ValueError):
        return set()


def squad(club_name="FC Baranovichi", mode="full", reserves=False):
    """Состав (см. _squad). Одинаковый ответ помним до первого действия в игре, но не дольше 30 с: одна работа читала
    всех игроков по 4 раза, по 2,4 с (22.07.2006, пользователь)."""
    import copy
    import time
    away = visiting() if VISITS["on"] and not reserves and club_name == "FC Baranovichi" else set()
    key, date = (club_name, reserves, tuple(sorted(away))), M.u32(ES.CURRENT_DATE)
    hit = _SQUAD.get(key)
    if not hit or hit[1] != date or hit[2] != M.ACTS[0] or time.time() - hit[0] > 30:
        acts = M.ACTS[0]
        res = _squad(club_name, mode, reserves or bool(away))
        if away:
            res = (res[0], [{**p, "team": 0} for p in res[1] if p["team"] == 0 or p["name"] in away])
        M.ACTS[0] = acts                           # внутри только вопросы игре «травмирован ли» — это не действия
        hit = _SQUAD[key] = (time.time(), date, acts, res)
    return copy.deepcopy(hit[3])


def _squad(club_name="FC Baranovichi", mode="full", reserves=False):
    """Игроки основы; reserves=True — вместе с дублем (16.12: лишние переведены туда, поле team: 0 основа, 1 дубль)."""
    club = ES.find_club(club_name)
    teams = struct.unpack("<2I", M.mem(M.u32(club + 0x68), 8))
    gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
    out = []
    for no, ptr in [(0, q) for q in M.team_players(teams[0])] + ([(1, q) for q in M.team_players(teams[1])] if reserves else []):
        if M.u32(ptr + 0xEC) in (0, 0xFFFFFFFF):      # 21.01.2010: в основе числился «вратарь» без имени с номером −1 (битая запись):
            continue                                  # перевод его в дубль ронял игру (26.11.2009), сравнения имён — разбор писем
        p = ES.read_player(ptr, gd)
        if not (p.get("name") or "").strip():
            continue
        p["team"] = no
        p["ptr"] = ptr                              # 14.12: для contracts.plan (uid = ptr+0xEC)
        p["value_gbp"] = struct.unpack("<i", M.mem(ptr + 0x24, 4))[0]   # 14.12: стоимость (экран $ = ×1.9)
        p["morale"] = M.mem(ptr + 0x48, 1)[0]      # 15.12: мораль 1..20 (≥19 Superb … ≤4 Very Poor)
        # 15.12: физсостояние — u16 ptr+0x0A (0..10000), ТОЛЬКО чтение. Пересчёт vfunc+0x1AC(0,1) (→ 0x77B2E0) убран:
        # он может менять состояние игры, а экран профиля показал 94% при 10000 в поле — расхождение не объяснено.
        # 13.06.2007: +0x08 — силы (усталость, травма), +0x0A — игровая практика. Раньше практику принимали за силы: Перес с 62 % вышел и отыграл матч
        # на 100 % сил, а Пинто (109) и Сарасек (107) два месяца не попадали в состав: не играл → практики нет → не ставим
        p["condition"], p["sharp"] = (x / 100.0 for x in struct.unpack("<2H", M.mem(ptr + 0x08, 4)))
        try:                                       # 15.12: травма — vfunc+0x30 (флаг, свойство 'Piin'), +0x3C → PLAYER_INJURY ('Pinj')
            lst = M.u32(ptr + 0x30)                # то же, что vfunc +0x30 (0xB6ECD0): есть список травм и он не пуст — без вызова игры (7 мс × 36 игроков)
            p["injured"] = bool(lst and M.mem(lst + 0x0C, 1)[0])
        except Exception:
            p["injured"] = False
        p["injury"] = p["out_until"] = None
        if p["injured"]:
            try:
                import injuries
                p["injury"], p["out_until"] = injuries.until(ptr, gd) or (None, None)
            except Exception:
                pass
        try:
            p["nation"] = M.fm_string(M.u32(ptr + 0x128) + 0x20)   # гражданство (лимит легионеров)
        except Exception:
            p["nation"] = None
        scores = {r: round(role_score(p, r), 2) for r in ROLE_POS}
        best = max(scores, key=scores.get)
        p["season"] = season_stats(ptr)
        p.update({"scores": scores, "best_role": best, "best": scores[best],
                  "fair_potential": fair_potential(p, scores[best])})
        ca, pa = struct.unpack("<hh", M.mem(ptr + CA_OFF, 4))
        p.update({"ca": ca, "pa": pa, "growth": (pa - ca) if pa > 0 else None})
        p["scores_ca"] = {r: round(ca_score(p, r), 2) for r in ROLE_POS}
        out.append(p)
    out.sort(key=lambda x: -x["best"])
    return gd, out


MIN_AGE = 16           # 15.12: минимальный возраст допуска в Первой лиге Беларуси (по колонке Inf «Ine»)
HOME_NATION = "Belarus"
SUBS = 7               # правило лиги (14.12): «7 subs named, maximum 4 used» (было 5)
MAX_FOREIGN = 4        # правило лиги до мода M11 (экран Rules, 14.12): «The match squad must have no more than 4 foreign players»
_LIMIT = {"v": None}


def max_foreign_now():
    """Сколько легионеров игра пускает в заявку сейчас (16.12, мод M11: лимит снят → 99); игра недоступна → прежние 4."""
    if _LIMIT["v"] is None:
        try:
            import mod_m11
            _LIMIT["v"] = mod_m11.limit()
        except Exception:
            return MAX_FOREIGN
    return _LIMIT["v"]


# 15.12: Сорочинский — Казахстан, второе гражданство Беларусь (профиль). Занимает ли он место легионера, решает игра:
# advance.match_day один раз ставит его «своим» (TRIAL_DUAL) и по отказу игры («… foreign players») пишет ответ в файл.
DUAL_PATH = DATA / "dual_nationality.json"      # {"players": {имя: второе гражданство}, "counts_as": "unknown|home|foreign"}
TRIAL_DUAL = False


def dual():
    try:
        return json.load(open(DUAL_PATH, encoding="utf-8"))
    except (OSError, ValueError):
        return {"players": {}, "counts_as": "unknown"}


def set_dual(answer):
    d = dual()
    d["counts_as"] = answer
    __import__("safe_json").dump(d, DUAL_PATH)


def is_foreign(p):
    if not p.get("nation") or p["nation"] == HOME_NATION:
        return False
    d = dual()
    if d["players"].get(p.get("name")) == HOME_NATION and (d["counts_as"] == "home" or (TRIAL_DUAL and d["counts_as"] == "unknown")):
        return False
    return True


def pick_442(players, exclude=(), max_foreign=None):
    """С лимитом легионеров (14.12): если в оптимальном XI иностранцев > max_foreign — исключить слабейшего из них
    (по силе в его слоте) и пересчитать; запасные — с учётом остатка лимита на всю заявку."""
    max_foreign = max_foreign_now() if max_foreign is None else max_foreign
    banned = set(exclude) | {p["name"] for p in players if p.get("injured")}   # 15.12: травмы — из памяти
    # 15.12: «Ine» на экране тактики — только у 15-летних (Хлебосолов, Радьков); 16-летние допущены → минимум 16 лет
    banned |= {p["name"] for p in players if (p.get("age") or 99) < MIN_AGE}
    exclude = banned
    for _ in range(20):
        xi, subs = _pick_442(players, banned)
        fx = [p for p in xi if is_foreign(p)]
        if len(fx) <= max_foreign or len([p for p in players if p["name"] not in banned]) <= 11:
            break
        banned.add(min(fx, key=lambda p: p["best"])["name"])
    left = max_foreign - sum(is_foreign(p) for p in xi)
    out = []
    for p in subs + [q for q in sorted(players, key=lambda q: -max((q.get("scores_ca") or q["scores"]).values()))
                     if q["name"] not in {x["name"] for x in xi} | set(exclude) and q not in subs]:
        if len(out) >= len(subs):
            break
        if is_foreign(p):
            if left <= 0:
                continue
            left -= 1
        out.append(p)
    return xi, out


TIRED = 70             # % сил: с меньшим запасом в основу не ставим, если есть кому играть (в матче таких меняем с 65 %)


READY_GK = 95
SHARP, RUSTY, PLAY_IN, PLAY_GAIN = 0.0033, 80, 3, 0.2   # сила за 1 % практики; «без практики» — ниже; столько таких наигрываем за матч; на сколько он должен быть сильнее
FORM_MAX = 1.10        # выше форма и мораль силу не поднимают


BACK_COND = 90                                       # 18.12.2026: кондиция от 90 % — готов, практику набирает в основе
GK_CLEAR = 1.5                                       # 18.12.2026: вратарь сильнее готового на столько — в основу и без практики
BACK_SHARP, BACK_FIELD, BACK_GK = 70, 0.92, 0.85      # 18.12.2026: практика ниже — в официальном сначала скамейка (полевой −8 %, вратарь −15 %)
FRIENDLY = {"on": False, "need": 80}   # товарищеский посреди сезона: играют те, кому нужна практика (auto/advance.match_day)
FRIENDLY_BOOST, OWN_PLACE = 1.6, 0.6


SAD = 7                  # мораль, с которой игрока поднимает только игра
SAD_OK = set()           # унылые из сильнейших одиннадцати: им скидку за мораль не считаем (заполняет _pick_442)


def _euro():
    """Ближайший официальный матч — еврокубок? Не узнали — считаем, что да (без поблажек)."""
    try:
        return __import__("bans").euro_now() is not False
    except Exception:
        return True


def fitness_factor(p):
    """15.12 (v1 состава): физсостояние и мораль — множители силы при выборе XI.
    Физсостояние ≥ 90% → 1.0; ниже — линейно до 0.6 при 60% (уставший играет хуже и рискует травмой);
    мораль 1..20 → 0.95…1.05 (10 — нейтрально); форма — средняя оценка сезона (≥3 матчей) → 0.95…1.05. Нет данных — 1.0."""
    if p.get("bare"):                                  # заявка на турнир: чистая сила, без сегодняшних сил, формы и морали
        return 1.0
    c = p.get("condition")
    if FRIENDLY["on"]:
        # 10.10.2009: товарищеский за пять дней до Red Star — Ортис, Токала и Аветисян вышли с практикой 100 %: им матч ничего не даёт, а травма
        # стоит дорого. Кому практика не нужна — тем ниже, чем он сильнее (уровень 100 и меньше — без скидки): играют запасные
        spare = FRIENDLY_BOOST if (p.get("sharp") or 100) < FRIENDLY["need"] else min(1.0, (100 / max(1, p.get("ca") or 100)) ** 2)
        if c is not None and c < 88:                   # 05.12.2009: Ортис после травмы (силы 57 %) вышел с дублем — надбавка за практику (×1,1)
            return 0.3 if c >= 75 else 0.1             # перевесила ×0,5. Уставший в товарищеском — только если больше некому
        return spare
    # 15.12: поле ptr+0x0A — НЕ кондиция экрана (скриншот: новички Con 93–95% при 50–66% в поле; Страх 94% при
    # 100%) → вероятно игровая форма (match fitness). Мягкий штраф: 90%+ → 1.0, 50% → 0.85, ниже — не меньше 0.8.
    # 17.06.2007: игра умножает навыки на силы (0xA66610: × силы / 10000, не ниже 0,5). Мягкий штраф остался от практики, и Ботвиньев с 77 % сил вышел вместо
    # здорового Свиркова
    f = 1.0 if c is None or c >= 97 else max(0.5, c / 97)
    # 13.06.2007: нехватка практики снимает с навыков до 1–3 пунктов из 20 (0xA8DAA0: (10250 − практика)/500 и /250 по шкале 1–100) → 62 % ≈ −12 % силы
    # 22.12.2026 (пользователь, третий раз):
    # 09.04.2016 Мьо Зо Тун (DC 13,2, практика ~60 %) ×0,88 проиграл Молашко (12,8). Практика в выбор состава не входит — набирается
    # только в матчах (правило fm2007-practice-not-a-bar); готовность решает кондиция (BACK_COND и TIRED ниже)
    s = None
    # 23.09 (пользователь): прежний штраф 0.15/40 держал Карасева (81) в запасе за
    # Поляковым (72): форма растёт только в матчах → не играет → форма низкая → не играет. Теперь штраф меньше.
    if c is not None and c < TIRED:                # 23.04.2007: Сарашек вышел с 61 % сил и был заменён на 5-й минуте — замена впустую
        f *= 0.80
    m = p.get("morale")
    # 03.05.2011 (probe/morale_back.py, 5 лет): мораль ≤ 6 сама растёт на 0,7 за 4 дня, а сыграл и выиграли — +8,9 ± 0,6, без победы — ≈ +4. Скидка за
    # уныние держала Эскобара (14,3) и Тамира (14,2) вне состава — и унылыми. Потеря в одном матче — до 6 % силы игрока, выигрыш — +5–7 % на следующие
    # → в матчах внутри страны унылый, который по чистой силе в одиннадцати (SAD_OK, _pick_442), — без скидки; в еврокубке — как есть
    if m and m <= SAD and p.get("name") in SAD_OK:
        m = 10
    # 03.11.2007 (код 0xA4E890 → 0xA8DAA0): каждый пункт морали — ±0,5 к навыку по шкале 1–100; средний навык у нас около 60 → 0,83 % силы за пункт
    g = 1.0 + ((m - 10) / 120.0 if m else 0.0)             # g — мораль и форма вместе, не больше ±10 %
    se = p.get("season") or {}                     # 15.12: форма — средняя оценка сезона при ≥3 матчах (6.8 — нейтрально)
    n, avg = (se.get("starts") or 0) + (se.get("subs") or 0), se.get("avg_rating")
    if avg and n >= 3:
        g *= min(1.05, max(0.95, 1.0 + (avg - 6.8) / 20.0))
    # 16.05.2007: Баранов 87 ×1,21 держал место против Ахаладзе 100 ×1,0 — новичок без матчей не мог выйти никогда
    # 24.10.2010: форма за последние 5 матчей (±6 %, голы до +6 %) из выбора убрана — 5437 выходов обеих карьер (probe/form_worth.py): балл такой
    # формы даёт следующей оценке 0,02 (90 %: −0,04…0,06), гол за 5 матчей — 0,00 гола. Средняя за сезон (выше) полезна: 0,18 за балл
    return f * max(0.90, min(FORM_MAX, g))


_FORM = {"at": None, "f": {}}


def recent_form(p):
    """22.10: свежая форма — последние 5 матчей. Карпов забил 5 за три матча (дважды выйдя на замену) и всё равно начинал в запасе: средняя за
    сезон меняется медленно. Оценка: ±6 % (7,0 — нейтрально); голы — до +6 % (по 1,5 %), только нападающим и крайним."""
    import player_talk
    import time
    path = player_talk.DATA / "matches.jsonl"
    try:
        if time.time() - _FORM.get("seen", 0) > 5:      # 300 тысяч обращений к файлу за обновление — раз в 5 с достаточно
            _FORM.update(seen=time.time(), stamp=path.stat().st_mtime)
        stamp = _FORM["stamp"]
        if _FORM["at"] != stamp:
            _FORM.update(at=stamp, f=player_talk.form())
        avg, games, goals = _FORM["f"].get(p["name"], (0, 0, 0))
    except (OSError, ValueError, KeyError):
        return 1.0
    if games < 2:
        return 1.0
    k = min(0.06, max(-0.06, (avg - 7.0) * 0.08))
    if p.get("best_role") in ("FC", "AMC", "ML", "MR"):
        k += min(0.06, 0.015 * goals)
    return 1.0 + k


def lineup_reasons(xi, subs, players, unav=None):
    """15.12: короткое объяснение выбора XI для ленты решений: слот — игрок (сила × множитель: физ/мор/форма) и
    кто из сильных не попал в основу из-за состояния."""
    def tag(p, slot):
        f = fitness_factor(p)
        extra = []
        if (p.get("condition") or 100) < 90:
            extra.append(f"силы {p['condition']:.0f}%")
        if (p.get("sharp") or 100) < RUSTY:
            extra.append(f"наигрываем, практика {p['sharp']:.0f}%")
        if p.get("morale") and p["morale"] <= 8:
            extra.append(f"мораль {p['morale']}")
        return f"{slot} {p['name'].split()[-1]} {sc(p, slot):.1f}×{f:.2f}" + (f" ({', '.join(extra)})" if extra else "")
    sc = lambda p, r: (p.get("scores_ca") or p["scores"])[r]      # 18.12.2026: та же шкала, что в _pick_442 (было scores — Перес 14,4 вместо 11,6)
    lines = [tag(p, s) for s, p in zip(SLOTS_442, xi)]
    chosen = {p["name"] for p in xi}
    out = []
    for p in players:
        if p["name"] in chosen:
            continue
        # 16.08.2009 (пользователь): здесь стояла сила на лучшей позиции
        # (Мукандьо 13,9 — не FC), и казалось, что в запасе нападающие сильнее основных. Теперь — позиция, за которую он
        # спорит (где обходит основного сильнее всего), и с кем
        dif = [(sc(p, s) - sc(p2, s), s, p2) for s, p2 in zip(SLOTS_442, xi) if s != "GK" or p.get("best_role") == "GK"]
        gap, slot, rival = max(dif, key=lambda x: x[0])
        if gap <= 0:
            continue
        who = f"{p['name'].split()[-1]} ({slot} {sc(p, slot):.1f} против {rival['name'].split()[-1]} {sc(rival, slot):.1f}"
        if p.get("injured"):
            out.append(f"{p['name'].split()[-1]} (травма)")
        elif (p.get("age") or 99) < MIN_AGE:
            out.append(f"{p['name'].split()[-1]} (не допущен: {p['age']} лет)")
        elif fitness_factor(p) < 0.97:
            out.append(f"{who}, ×{fitness_factor(p):.2f} против ×{fitness_factor(rival):.2f})")
    # 18.12.2026: кто из сильных не в заявке вовсе (не в пуле выбора) — по списку недоступных
    weakest = min(sc(p, s) for s, p in zip(SLOTS_442, xi))
    gone = [f"{n.split()[-1]} ({v[0] if isinstance(v, list) else v})" for n, v in (unav or {}).items()
            if any(q["name"] == n and max((q.get("scores_ca") or q["scores"]).values()) >= weakest for q in players)]
    return "; ".join(lines) + (". Вне основы: " + ", ".join(out) if out else "") + (". Не в заявке: " + ", ".join(gone) if gone else "")


def _play_in(players, xi, sc):
    """Наиграть сильных без практики: она растёт только в матчах, примерно +11 % за игру (Перес 62 → 73 → 84 → 94). Не больше PLAY_IN таких в основе сразу,
    и только если с практикой он сильнее того, кого заменит, на PLAY_GAIN."""
    if not any("sharp" in p for p in players):
        return xi
    full = lambda p: fitness_factor({**p, "sharp": 100.0})
    rusty = lambda p: (p.get("sharp") or 100) < RUSTY
    left = PLAY_IN - sum(rusty(p) for p in xi)
    names = {p["name"] for p in xi}
    cand = [p for p in players if p["name"] not in names and rusty(p) and (p.get("condition") or 100) >= 88 and p.get("best_role") != "GK"]
    xi = list(xi)
    while left > 0:
        best = max(((sc(p, r) * full(p) - sc(xi[i], r) * full(xi[i]), i, k) for k, p in enumerate(cand) for i, r in enumerate(SLOTS_442)
                    if r != "GK" and not rusty(xi[i])), default=None)
        if not best or best[0] < PLAY_GAIN:
            break
        xi[best[1]] = cand.pop(best[2])
        left -= 1
    return xi


DEF_SLOTS, DEF_SHRINK, DEF_STEP, DEF_MAX = ("DC", "DL", "DR"), 10, 0.08, 0.06
_DEF = {"stamp": None, "f": {}}


def _def_row(m):
    """Запись матча → ({uid четвёрки обороны}, пропущено); матч не до конца → None."""
    fr, us = m["frames"][-1], m["us"]
    return ({int(r[0]) for r in fr["rows"][us][1:5]}, fr["score"][1 - us]) if fr["min"] >= 85 else None


def _att_rows(m):
    """Запись матча → [(uid нападающего, минуты, удары)]; матч не до конца → None."""
    fr, us, F = m["frames"][-1], m["us"], m["fields"]
    si, oi = F.index("shots"), F.index("off_min") if "off_min" in F else None
    return [(int(r[0]), (oi is not None and r[oi]) or 90, r[si] or 0) for r in fr["rows"][us][9:11]] if fr["min"] >= 85 else None


def def_impact():
    """Защитник на деле (18.12.2026, разбор спада по просьбе пользователя): пропущенные за матч, когда он в четвёрке
    обороны, против матчей без него (match_live с 26.07.2008, матчи до конца). Паспорт держал Мьо Зо Туна (DC 14,0) выше
    Пикадо (13,6), а с Туном пропускали 1,56 за матч против 0,91 без него, с Пикадо 1,00 против 1,39. Множитель к силе
    в слотах защиты: разница × DEF_STEP, сжатая к нулю долей n/(n+DEF_SHRINK), не больше ±DEF_MAX. → {uid: множитель}"""
    import glob
    import os
    import time as _t
    if _DEF.get("seen") and _t.time() - _DEF["seen"] < 60:      # 18.12.2026: glob на каждый вызов — 12 400 раз за обмен зарплат, 78 с
        return _DEF["f"]
    _DEF["seen"] = _t.time()
    files = sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "match_live", "20??-??-??.json")))
    stamp = (len(files), files[-1] if files else None)
    if _DEF["stamp"] == stamp:
        return _DEF["f"]
    rows = []
    for f in files:
        if os.path.basename(f) < "2008-07-26":
            continue
        r = __import__("match_digest").get(f, "def_impact", _def_row)
        if r:
            rows.append(r)
    out = {}
    for u in {u for b, _ in rows for u in b}:
        on = [ga for b, ga in rows if u in b]
        off = [ga for b, ga in rows if u not in b]
        if len(on) < 3 or len(off) < 3:
            continue
        diff = sum(on) / len(on) - sum(off) / len(off)          # + — с ним пропускаем больше
        k = len(on) / (len(on) + DEF_SHRINK)
        out[u] = 1.0 - max(-DEF_MAX, min(DEF_MAX, diff * DEF_STEP * k))
    _DEF.update(stamp=stamp, f=out)
    return out


# 16.09.2012 (probe/fc_predict.py, 402 выхода форварда): прошлые голы за 90′ не предсказывают ни его голы (−0,6 ± 0,4), ни голы команды, а прошлые удары
# предсказывают его удары (0,84 ± 0,13; уровень CA рядом с ними ничего не добавляет) и удары команды (1,2 ± 0,4). Связь с голами команды не доказана
# (−0,1 ± 0,2) → поправка скромная: лишний удар за 90′ = +4 % силы, предел тот же, DEF_MAX
ATT_SLOTS, ATT_STEP = ("FC",), 0.04
_ATT = {"stamp": None, "f": {}}


def att_impact():
    """Нападающий на деле (18.12.2026): забитые за матч, когда он в паре нападающих (слоты 9–10 match_live), против матчей без
    него. Паспорт ставил вперёд Туна и Скелаца (14,6), а Оливейру (13,5; 12 голов в 2009 г.) — на левый фланг; Скелац — 3 гола
    с 27 ударов. Множитель силы в слотах FC: 1 + разница × DEF_STEP × n/(n+DEF_SHRINK), не больше ±DEF_MAX. → {uid: множитель}"""
    import glob
    import os
    import time as _t
    if _ATT.get("seen") and _t.time() - _ATT["seen"] < 60:
        return _ATT["f"]
    _ATT["seen"] = _t.time()
    files = sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "match_live", "20??-??-??.json")))
    stamp = (len(files), files[-1] if files else None)
    if _ATT["stamp"] == stamp:
        return _ATT["f"]
    rows, late = [], []                    # late — последние три сезона: среднее по ним, в низших лигах ударов было больше
    for f in files:
        if os.path.basename(f) < "2008-07-26":
            continue
        got = __import__("match_digest").get(f, "att_shots", _att_rows) or []
        rows += got
        if int(os.path.basename(f)[:4]) >= int(os.path.basename(files[-1])[:4]) - 2:
            late += got
    # до 16.09.2012 считали личные голы, теперь удары за 90′ (см. ATT_STEP). Командная разница с ним/без него не различала (у всех ~0,98) — личные голы за матч в старте нападающим:
    # средний 0,46; Оливейра 0,47 (60 матчей), Демидчик 0,68, Скелац 0,31, Пьер-Луи 0,21
    out, mins = {}, sum(t for _, t, _ in late)
    avg = 90 * sum(n for _, _, n in late) / mins if mins else 0
    for u in {x[0] for x in rows}:
        t, n = sum(x[1] for x in rows if x[0] == u), sum(x[2] for x in rows if x[0] == u)
        if t < 270:
            continue
        k = t / (t + 90 * DEF_SHRINK)
        out[u] = 1.0 + max(-DEF_MAX, min(DEF_MAX, (90 * n / t - avg) * ATT_STEP * k))
    _ATT.update(stamp=stamp, f=out)
    return out


def _def_factor(p, r):
    if r in ATT_SLOTS and p.get("ptr"):
        try:
            import fmmem as _M
            return att_impact().get(_M.u32(p["ptr"] + 0xEC), 1.0)
        except Exception:
            return 1.0
    if r not in DEF_SLOTS or not p.get("ptr"):
        return 1.0
    try:
        import fmmem as _M
        return def_impact().get(_M.u32(p["ptr"] + 0xEC), 1.0)
    except Exception:
        return 1.0


def _pick_442(players, exclude=()):
    """Оптимальное назначение (венгерский алгоритм, formation.hungarian): максимум суммы силы игроков в слотах 4-4-2.
    Было жадно по слотам — 14.12 (09.05.2006) теряло 4.9 силы: Кудаш (DC 8.1) на ML 3.0 вместо Сорочинский DR +
    Беспанский MR. exclude — недоступные (травма/дисквалификация): в состав и запас не попадают."""
    import formation
    allp, players = players, [p for p in players if p["name"] not in set(exclude)]
    if len(players) < 11:                             # 19.12.2026: 13.12.2011 «назначение невозможно: слотов 11, игроков 10» ×3 —
        # в межсезонье часть уехала в сборные (keep 21 день), и пульт/работы клуба стояли. Не падаем: добираем недоступных по силе
        # (для расчётов клуба; на матч их всё равно не поставит игра)
        # 19.12.2026 (пользователь): добирали по общей силе — нападающий 15+ встал ЦЗ (6,2).
        # Теперь берём всех, а недоступных — со скидкой: назначение само ставит их только на пустые места и выбирает того, кто для
        # этого места лучше (защитник на место защитника)
        out = {p["name"] for p in allp if p not in players}
        players = list(allp)
        pen = lambda p: (0.05 if p.get("injured") else 0.3) if p["name"] in out else 1.0
    else:
        pen = lambda p: 1.0
    sc = lambda p, r: (p.get("scores_ca") or p["scores"])[r]      # 15.12: состав — по CA игры × позиции
    # 18.12.2026 (пользователь;
    # 19.04.2011 Гомес в воротах с практикой 52 %, 0:3): в официальном матче без практики — сначала со скамейки (замена на 60′
    # даёт практику, match._practice_subs), в основу — только если и с этой скидкой сильнее
    # 18.12.2026 (пользователь): вратаря на замену не выпускают — практику
    # он набирает только в основе. Явно сильнее готового (на GK_CLEAR) — без скидки за практику
    fit_gk = max((sc(p, "GK") for p in players if p.get("best_role") == "GK" and (p.get("sharp") or 100) >= BACK_SHARP), default=0)
    # 18.12.2026, позже (пользователь): скидка — только тем,
    # кто и по силам не готов (кондиция ниже BACK_COND); готовым по силам практику набирать в основе
    back = lambda p, r: 1.0 if FRIENDLY["on"] or (p.get("sharp") or 100) >= BACK_SHARP or (p.get("condition") or 100) >= BACK_COND \
        or r == "GK" and sc(p, "GK") >= fit_gk + GK_CLEAR else (BACK_GK if r == "GK" else BACK_FIELD)
    # 20.12.2026 (разбор матчей): Гомес сильнее N'Diaye (15,1 против 14,6), но в 2013 сидел в запасе 24 матча — множитель 0,34–0,87 за
    # практику и форму, а практику вратарь набирает только в основе (замкнутый круг; правило пользователя).
    # Вратарь, готовый по силам (кондиция ≥ BACK_COND), — по чистой силе
    gk_ready = lambda p, r: r == "GK" and not FRIENDLY["on"] and (p.get("condition") or 100) >= BACK_COND
    # 17.02.2011 («Атлетико» дома, 1:3): Чернорукову (13,77) мораль 7 не посчитали, а Колбик (13,64, мораль 14) в деле сильнее на 0,67. Практика в
    # fitness_factor с 22.12.2026 не входит → снимаем только скидку back, мораль и форма считаются и вратарю
    fit = lambda p, r: fitness_factor(p) * (1.0 if gk_ready(p, r) else back(p, r))
    # 08.02.2011, товарищеский с Мозырем: вратарь Диаките вышел центральным защитником (7,5 × 1,6 за практику обошли Силла 14,0 × 0,5), Геральдо —
    # правым защитником. Практика не на своём месте игроку ничего не даёт: чужое место — только если своих нет
    own = lambda p, r: 0.3 if FRIENDLY["on"] and familiarity(p["position_raw"], r) < OWN_PLACE else 1.0
    SAD_OK.clear()
    if not FRIENDLY["on"] and any((p.get("morale") or 10) <= SAD for p in players) and not _euro():
        ready = [p for p in players if (p.get("condition") or 100) >= 88]
        if len(ready) >= 11:
            top = formation.hungarian([[-sc(p, r) * _def_factor(p, r) * pen(p) for p in ready] for r in SLOTS_442])
            SAD_OK.update(ready[top[s]]["name"] for s in range(11) if (ready[top[s]].get("morale") or 10) <= SAD)
    a = formation.hungarian([[-sc(p, r) * fit(p, r) * _def_factor(p, r) * pen(p) * own(p, r) for p in players] for r in SLOTS_442])
    xi = [players[a[s]] for s in range(11)]
    if (xi[0].get("condition") or 100) < READY_GK:     # 20.06.2007: после травмы вратарь выходит только с явным запасом силы: вратаря не прикроют, а замен три
        ready = [p for p in players if p.get("best_role") == "GK" and (p.get("condition") or 100) >= READY_GK]
        # 20.12.2026: здесь тоже без штрафа за практику и форму (иначе Герра 12,95 обходил N'Diaye 14,68 — у того практика 57 %)
        gkv = lambda p: sc(p, "GK") * fitness_factor(p)
        best = max(ready, key=gkv, default=None)
        if best and gkv(best) > gkv(xi[0]) - 0.7:
            xi[0] = best
    xi = _play_in(players, xi, sc)                     # 18.12.2026: наигрывать готовых по силам — и в официальных (решение пользователя)
    used = {p["name"] for p in xi}
    # 15.12: запасные — по CA × позиции (было по role_score: Кожеко CA 40 попадал раньше Страха CA 53)
    bench = sorted((p for p in players if p["name"] not in used),
                   key=lambda p: -max((p.get("scores_ca") or p["scores"]).values()) * fitness_factor(p))
    gk = [p for p in bench if p["best_role"] == "GK"][:1]            # запасной вратарь обязательно
    # 15.12: Верас 29.07 — травма ЛЗ Котюка, на скамейке ни одного защитника слева → вышел Карасев (MC).
    # Сначала по одному лучшему на роль (DL, DR, DC, MC, ML, MR, FC), если замены этого уровня на скамейке ещё нет;
    # затем — сильнейшие.
    sca = lambda p, r: (p.get("scores_ca") or p["scores"])[r] * fitness_factor(p)
    subs = list(gk)
    for r in ("DL", "DR", "DC", "MC", "ML", "MR", "FC"):
        if len(subs) >= SUBS:
            break
        rest = [p for p in bench if p not in subs]
        if not rest:
            break
        best = max(rest, key=lambda p: sca(p, r))
        covered = any(sca(q, r) >= 0.85 * sca(best, r) for q in subs if q["best_role"] != "GK")
        if not covered and sca(best, r) >= 3.0:
            subs.append(best)
    subs += [p for p in bench if p not in subs][:SUBS - len(subs)]    # остальные по силе
    return xi, _with_talent(_scorer(subs, bench), bench)


TALENT_AGE, TALENT_GAP, TALENT_CA = 21, 20, 75


def talents(players):
    """Молодые с большим запасом роста, уже годные на полчаса в основе: имена, самый перспективный первым.
    20.12.2026 (пользователь): готовность — по правилу engine/prospects_watch.py (разрыв с основным
    на месте/, в товарищеском — и «кубок/товарищеские»), ближайший к основному первым. Нет свежего расчёта — прежнее правило ниже."""
    try:
        import prospects_watch
        got = prospects_watch.ready_names(players, friendly=FRIENDLY["on"])
        if got is not None:
            return got
    except Exception:
        pass
    t = [p for p in players if (p.get("age") or 99) <= TALENT_AGE and (p.get("ca") or 0) >= TALENT_CA and (p.get("pa") or 0) - p["ca"] >= TALENT_GAP]
    return [p["name"] for p in sorted(t, key=lambda p: -p["pa"])]


def _with_talent(subs, bench):
    """Последнее место в запасе — таланту: без места в заявке он не получит ни минуты, а рост зависит от игрового времени."""
    # 29.03.2010: 447 месяцев наших молодых — кто играет в основе, растёт не быстрее (3+ матча 1,31 уровня в месяц, ни одного 1,26; ±0,2), дело в запасе
    # роста → в еврокубке место в запасе отдаём сильнейшему
    try:
        import bans
        if not FRIENDLY["on"] and bans.euro_now():
            return subs
    except Exception:
        pass
    t = talents([p for p in bench if (p.get("condition") or 100) >= 88])
    if not t or len(subs) < SUBS or any(p["name"] in t for p in subs):
        return subs
    return subs[:-1] + [next(p for p in bench if p["name"] == t[0])]


SCORER, KEEN = 14, 1.0      # точность, с которой нападающий ценен на полчаса; насколько точнее он должен быть тех, кто уже в запасе


def _scorer(subs, bench):
    """30.06.2007: Браво (точность 18, силы 100 %) без практики не попадал даже в запас: в нём сидели двое на левый фланг. По 18 матчам
    разницу в ударах лучше всего объясняет разница в силе нападающих → меткий нападающий в запасе обязателен."""
    fin = lambda p: (p.get("attributes") or p.get("attrs") or {}).get("Finishing") or 0
    fc = lambda p: familiarity(p["position_raw"], "FC") >= 0.9
    cand = [p for p in bench if p not in subs and fc(p) and fin(p) >= SCORER and (p.get("condition") or 100) >= 88]
    best = max(cand, key=fin, default=None)
    if not best or any(fc(p) and fin(p) >= fin(best) - KEEN for p in subs):
        return subs
    val = lambda p, r: (p.get("scores_ca") or p["scores"])[r] * fitness_factor(p)
    roles = ("DL", "DR", "DC", "MC", "ML", "MR", "FC")

    def loss(p):
        """Сколько силы запас теряет без него на самом больном месте (остальные и новый нападающий остаются)."""
        rest = [q for q in subs if q is not p and q["best_role"] != "GK"] + [best]
        return max(val(p, r) - max(val(q, r) for q in rest) for r in roles)
    out = min((p for p in subs if p["best_role"] != "GK"), key=loss, default=None)
    return [best if p is out else p for p in subs] if out else subs




def verdicts(players, xi, subs):
    """Решение скрипта по каждому игроку (правила v1, детерминированно) + причина."""
    xi_names = {p["name"]: SLOTS_442[i] for i, p in enumerate(xi)}
    sub_names = {p["name"] for p in subs}
    strengths = sorted(p["best"] for p in players)
    median = strengths[len(strengths) // 2]
    for p in players:
        age, best, pot = p["age"] or 25, p["best"], p["fair_potential"]
        growth = p.get("growth")
        talent = (growth is not None and growth >= 30 and age <= 21) or (growth is None and pot - best >= 3 and age <= 21)
        if p["name"] in xi_names:
            v, why = "основа", f"лучший доступный на {xi_names[p['name']]} ({p['scores'][xi_names[p['name']]]:.1f})"
            if p["scores"][xi_names[p["name"]]] < best - 1.5:
                why += f"; играет не на своей позиции (лучше всего {p['best_role']} {best:.1f}) — искать игрока на позицию"
        elif talent:
            v, why = "развивать", f"{age} лет, запас роста {growth if growth is not None else round(pot - best, 1)}: игровая практика, индивидуальные тренировки, продлить контракт"
        elif p["name"] in sub_names:
            v, why = "ротация", f"запасной: сила {best:.1f} в роли {p['best_role']}"
        elif age >= 29 and best < median:
            v, why = "продать / освободить", f"{age} лет, сила {best:.1f} ниже медианы состава {median:.1f}, роста не будет"
        else:
            v, why = "резерв", f"сила {best:.1f} ({p['best_role']}), вне заявки"
        p["verdict"], p["verdict_why"] = v, why
    return players


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--club", default="FC Baranovichi")
    ap.add_argument("--mode", choices=["full", "fair"], default="full")
    ap.add_argument("--xi", action="store_true")
    ap.add_argument("--player")
    a = ap.parse_args()
    gd, pl = squad(a.club, a.mode)
    if a.player:
        p = next(x for x in pl if a.player.lower() in x["name"].lower())
        print(p["name"], p["age"], p["positions"], "CA/PA", p.get("ca"), p.get("pa"))
        for r, s in sorted(p["scores"].items(), key=lambda kv: -kv[1]):
            print(f"  {r:4s} {s:5.2f}  навык {role_skill(p['attrs'], r):5.2f}  позиция {familiarity(p['position_raw'], r):.2f}")
        w = WEIGHTS[ROLE_WEIGHTS[p["best_role"]]]
        print("  вклад в", p["best_role"], ":", ", ".join(f"{k} {p['attrs'][k]}×{v}" for k, v in w.items()))
        return
    print(f"{a.club} — {gd}, режим {a.mode}, веса {WEIGHTS_VERSION}")
    hdr = f"{'Игрок':24s}{'Воз':>4s} {'Позиции':18s}{'Роль':>5s}{'Сила':>6s}"
    hdr += f"{'CA':>5s}{'PA':>5s}{'Рост':>5s}" if a.mode == "full" else ""
    print(hdr + f"{'Потолок*':>9s}  Топ-3 роли")
    for p in pl:
        top3 = sorted(p["scores"].items(), key=lambda kv: -kv[1])[:3]
        line = f"{p['name']:24s}{p['age']:>4} {p['positions'][:17]:18s}{p['best_role']:>5s}{p['best']:6.2f}"
        if a.mode == "full":
            line += f"{p['ca']:5d}{p['pa']:5d}{(p['growth'] if p['growth'] is not None else 0):5d}"
        print(line + f"{p['fair_potential']:9.1f}  " + ", ".join(f"{r} {s:.1f}" for r, s in top3))
    print("* потолок — честный прогноз (1..20) без PA")
    xi, subs = pick_442(pl)
    verdicts(pl, xi, subs)
    for p in pl:
        print(f"  {p['name']:24s} {p['verdict']:20s} {p['verdict_why']}")
    print("\nСостав движка 4-4-2:", ", ".join(f"{SLOTS_442[i]} {p['name']} {p['scores'][SLOTS_442[i]]:.1f}"
                                          for i, p in enumerate(xi)))
    print("Запасные:", ", ".join(p["name"] for p in subs))
    DATA.mkdir(exist_ok=True)
    json.dump({"date": gd, "mode": a.mode, "weights": WEIGHTS_VERSION, "players": pl,
               "xi_442": [p["name"] for p in xi], "subs": [p["name"] for p in subs]},
              open(DATA / "ratings.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if a.xi:
        cfg = {"xi": [p["name"] for p in xi], "subs": [p["name"] for p in subs], "pause": 0.5,
               "source": f"engine/rating.py {WEIGHTS_VERSION} {gd}"}
        json.dump(cfg, open(HERE.parent / "auto" / "lineup_current.json", "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print("записано auto/lineup_current.json")


if __name__ == "__main__":
    main()
