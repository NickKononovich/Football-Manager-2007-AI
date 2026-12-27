"""Тренировки — расписания клуба, детерминированно, без ИИ.

  python -I training.py show                 — расписания и значения категорий
  python -I training.py set 0 Tactics=14 ...  — записать категории расписания (0 General, 1 Goalkeepers, 2 General P/T,
                                               3 Goalkeepers P/T, 4 General Yth, 5 Goalkeepers Yth)

Найдено 14.12.2026: TRAINING_HUMAN_INFO нашего клуба (+0x0C CLUB) → +0x20 TRAINING_SCHEDULE_LIST [vptr][массив][число 6];
элемент — структура TRAINING_SCHEDULE без vtable: +0 номер, +1..+9 категории (байт 0..25, «Medium» = 11) в порядке экрана:
Strength, Aerobic, Goalkeeping, Tactics, Ball Control, Defending, Attacking, Shooting, Set Pieces.
Запись байта держится в памяти; что игра применяет её к тренировке — проверяется (экран расписания / рост атрибутов).
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402

DATA = HERE.parent / "data"
CATS = ["Strength", "Aerobic", "Goalkeeping", "Tactics", "Ball Control", "Defending", "Attacking", "Shooting", "Set Pieces"]
NAMES = ["General", "Goalkeepers", "General (P/T)", "Goalkeepers (P/T)", "General (Yth)", "Goalkeepers (Yth)"]


_INFO = {"o": None, "pid": None}


def schedule_list():
    import rating as R
    club = R.ES.find_club("FC Baranovichi")
    mine = lambda o: M.rtti(o) == ".?AVTRAINING_HUMAN_INFO@@" and M.u32(o + 0x0C) == club
    if _INFO["o"] and _INFO["pid"] == M._pid and mine(_INFO["o"]):
        return _INFO["o"] + 0x20
    for o in M.objects("TRAINING_HUMAN_INFO", all=1)[0]:
        if mine(o):
            _INFO.update(o=o, pid=M._pid)
            return o + 0x20
    raise LookupError("TRAINING_HUMAN_INFO нашего клуба не найден")


def schedules():
    L = schedule_list()
    arr, n = M.u32(L + 4), M.u32(L + 8) & 0xFFFF
    out = []
    for i in range(n):
        p = M.u32(arr + 4 * i)
        if not p:                                     # 15.12: удалённое расписание оставляет пустое место, номера не сдвигаются
            out.append({"idx": None, "name": f"(пусто {i})", "addr": None, "values": {}})
            continue
        r = M.mem(p, 10)
        out.append({"idx": r[0], "name": NAMES[r[0]] if r[0] < len(NAMES) else str(r[0]), "addr": hex(p),
                    "values": dict(zip(CATS, r[1:10]))})
    return out


def _person_part(ptr):
    """Персона-подобъект игрока (виртуальная база): ptr + [[ptr+4]+4] + 4."""
    return ptr + M.u32(M.u32(ptr + 4) + 4) + 4


def player_training(ptr):
    """Тренировочные данные игрока: vfunc +0x2B4 персоны (0x867980 читает *ret = индекс расписания).
    14.12: = персона − 0x74; +0 int индекс расписания (0 General, 1 GK, 2 General P/T, 3 GK P/T, 4 Yth, 5 GK Yth), +4 = 9."""
    pp = _person_part(ptr)
    return int(M.get("/call", ro=1, fn=hex(M.u32(M.u32(pp) + 0x2B4)), this=hex(pp), args="")["ret"], 16)


def player_schedule(ptr):
    t = player_training(ptr)
    return struct.unpack("<i", M.mem(t, 4))[0] if t else None


def set_player_schedule(ptr, idx, why="Тренировки: расписание игрока"):
    t = player_training(ptr)
    old = struct.unpack("<i", M.mem(t, 4))[0]
    M.write(t, struct.pack("<i", int(idx)))
    fmapi.log({"type": "decision", "text": why, "detail": f"{M.person_name(ptr)}: расписание {old}→{idx}"})
    return old


def set_schedule(idx, values, why="Тренировки"):
    s = next(x for x in schedules() if x["idx"] == idx)
    p = int(s["addr"], 16)
    for k, v in values.items():
        M.write(p + 1 + CATS.index(k), bytes([max(0, min(25, int(v)))]))
    fmapi.log({"type": "decision", "text": f"{why}: расписание {s['name']}",
               "detail": ", ".join(f"{k} {s['values'][k]}→{v}" for k, v in values.items())})
    return schedules()


# Правило v1 (14.12): центр и передачи — наша слабость (opponent.py: центр −4…−46%) → Tactics/Ball Control/Aerobic выше,
# Shooting/Set Pieces ниже; сумма ≈ прежней (нагрузка и риск травм — те же). Вратарские расписания не трогаем.
PLAN_V1 = {
    0: {"Strength": 10, "Aerobic": 13, "Goalkeeping": 0, "Tactics": 14, "Ball Control": 14, "Defending": 11,
        "Attacking": 11, "Shooting": 9, "Set Pieces": 8},
    2: {"Strength": 7, "Aerobic": 8, "Goalkeeping": 0, "Tactics": 9, "Ball Control": 9, "Defending": 7,
        "Attacking": 7, "Shooting": 5, "Set Pieces": 5},
    4: {"Strength": 10, "Aerobic": 11, "Goalkeeping": 0, "Tactics": 7, "Ball Control": 10, "Defending": 7,
        "Attacking": 7, "Shooting": 7, "Set Pieces": 3},
}


# Правило v2 (14.12, пользователь). Своих расписаний с именем не создать (объект = индекс + 9 байт,
# имя по индексу) → общие расписания 0/2/4 перепрофилированы ПОД ЛИНИИ, вратари — все на 1.
LINE_SCHEDULE = {"DEF": 0, "MID": 2, "ATT": 4, "GK": 1}
PLAN_V2 = {
    0: {"Strength": 16, "Aerobic": 15, "Goalkeeping": 0, "Tactics": 16, "Ball Control": 9, "Defending": 17,
        "Attacking": 5, "Shooting": 4, "Set Pieces": 7},                 # защита
    2: {"Strength": 14, "Aerobic": 17, "Goalkeeping": 0, "Tactics": 16, "Ball Control": 13, "Defending": 11,
        "Attacking": 12, "Shooting": 9, "Set Pieces": 7},                # полузащита
    4: {"Strength": 15, "Aerobic": 14, "Goalkeeping": 0, "Tactics": 12, "Ball Control": 12, "Defending": 4,
        "Attacking": 16, "Shooting": 18, "Set Pieces": 7},               # атака
}
ROLE_LINE = {"GK": "GK", "DC": "DEF", "DR": "DEF", "DL": "DEF", "MC": "MID", "MR": "MID", "ML": "MID",
             "FC": "ATT", "AMC": "ATT", "AMR": "ATT", "AML": "ATT", "DM": "MID", "DMC": "MID", "WBR": "DEF", "WBL": "DEF"}


def line_role(R, q):
    """Роль для линии тренировок: по позиции в игре (знание позиции, 20 = естественная), оценка — при равенстве.
    14.12: по одной оценке Новиков (M C) попал во вратари."""
    # 15.12: при равном знании позиции решала role_score (ложная модель) → Карасев (M C) попал в ATTACKERS, Карпов
    # (AM RC, F C) — в вингеры. При равенстве — приоритет: FC, DC, фланг полузащиты, MC, крайний защитник, AM.
    pri = ["GK", "FC", "DC", "ML", "MR", "MC", "DL", "DR", "AMR", "AML", "AMC", "DMC", "WBR", "WBL"]
    rank = lambda r: -(pri.index(r) if r in pri else len(pri))
    best = max(R.ROLE_POS, key=lambda r: (R.familiarity(q["position_raw"][:24], r), rank(r)))      # группа тренировок — по линии и краю, а не по клетке: вингер атаки (Сичяк) — тоже WINGER
    pr = q["position_raw"]
    wb, d, m = pr[R.FM_ROLES.index("WB")], pr[R.FM_ROLES.index("D")], pr[R.FM_ROLES.index("M")]
    if best in ("ML", "MR") and wb >= 15 and wb > m:      # 15.12: Котюк (WB L) — крайний защитник, не вингер
        best = "DL" if best == "ML" else "DR"
    return best


def apply_plan_v2():
    """Расписания 0/2/4 = защита/полузащита/атака (PLAN_V2); каждого игрока — на расписание его линии
    (лучшая роль rating.role_score); вратари — на 1. Пишет data/training.json."""
    import rating as R
    for idx, vals in PLAN_V2.items():
        set_schedule(idx, vals, "Тренировки v2 (по линиям)")
    club = R.ES.find_club("FC Baranovichi")
    team = M.u32(M.u32(club + 0x68))
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    moves = []
    for ptr in M.team_players(team):
        q = R.ES.read_player(ptr, gd)
        best = line_role(R, q)
        line = ROLE_LINE.get(best, "MID")
        old = set_player_schedule(ptr, LINE_SCHEDULE[line], f"Тренировки v2: {line}")
        moves.append({"name": q.get("name"), "best": best, "line": line, "from": old, "to": LINE_SCHEDULE[line]})
    json.dump({"plan": "v2", "schedules": schedules(), "players": moves},
              open(DATA / "training.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return moves


def ensure_v2():
    """Держать план v2 (вызывается после каждого обновления движка): значения расписаний 0/2/4 и привязку игроков к
    линиям. Если игра вернула игрока (P/T → 2/3, юниор → 4/5) или пришёл новый — переназначить и записать в журнал.
    Возвращает число исправлений (0 — всё держится)."""
    import rating as R
    fixes = 0
    moves = []
    for s in schedules():
        want = PLAN_V2.get(s["idx"])
        if want and any(s["values"][k] != v for k, v in want.items()):
            set_schedule(s["idx"], want, "Тренировки v2: значения расписания сбросились — восстановлено")
            fixes += 1
    team = M.u32(M.u32(R.ES.find_club("FC Baranovichi") + 0x68))
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    for ptr in M.team_players(team):
        q = R.ES.read_player(ptr, gd)
        best = line_role(R, q)
        want = LINE_SCHEDULE[ROLE_LINE.get(best, "MID")]
        cur = player_schedule(ptr)
        if cur != want:
            set_player_schedule(ptr, want, f"Тренировки v2: {q.get('name')} → линия {ROLE_LINE.get(best, 'MID')}")
            fixes += 1
        moves.append({"name": q.get("name"), "best": best, "line": ROLE_LINE.get(best, "MID"), "from": cur, "to": want})
    json.dump({"plan": "v2", "schedules": schedules(), "players": moves},       # для пульта — всегда актуально
              open(DATA / "training.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return fixes


# Назначение тренеров (14.12): TRAINING_HUMAN_INFO+0x10 — массив записей {+0 тренер (ACTUAL_NON_PLAYER = «вид»+0x34),
# +4 флаги 18 байт: 9 категорий основы (порядок CATS) + 9 молодёжи?}; сейчас 1 запись — Omelyusik на всех (все 1).
CAT_ATTR = {"Strength": "Fitness", "Aerobic": "Fitness", "Goalkeeping": "Goalkeepers", "Tactics": "Tactical",
            "Ball Control": "Technical", "Defending": "Defending", "Attacking": "Attacking", "Shooting": "Attacking",
            "Set Pieces": "Technical"}


def coach_assignments():
    """[{coach, name, flags: {категория: 0/1} (основа), youth: [...9]}] из TRAINING_HUMAN_INFO+0x10."""
    o = schedule_list() - 0x20
    data, n = M.u32(o + 0x14), M.u32(o + 0x18) & 0xFFFF
    out = []
    for i in range(n):
        e = M.u32(data + 4 * i)
        r = M.mem(e, 0x16)
        c = struct.unpack_from("<I", r, 0)[0]
        v = c - 0x34
        try:
            name = f"{M.fm_string(M.u32(v + 0x60) + 0x1C)} {M.fm_string(M.u32(v + 0x64) + 0x1C)}"
        except Exception:
            name = hex(c)
        out.append({"entry": hex(e), "coach": hex(c), "name": name, "flags": dict(zip(CATS, r[4:13])), "youth": list(r[13:22])})
    return out


def category_work():
    """Сколько работы на категории: сумма ползунков всех, кто тренируется. Байты CLUB+0x149 для этого не годятся (20.10.2007: скачут от дня к дню,
    на Tactics оказалось четверо). 30.09.2007 с одним тренером Average была только Tactics; у остальных было не больше 0,7 от неё."""
    import rating as R
    sch, work = schedules(), {c: 0 for c in CATS}
    for p in R.squad(mode="fast", reserves=True)[1]:
        k = player_schedule(p["ptr"])
        if 0 <= k < len(sch) and sch[k]["addr"]:
            for c in CATS:
                work[c] += sch[k]["values"].get(c, 0)
    return work


def spare_coaches(plan, rows, attrs):
    """Тренеры без категории — вторыми туда, где нагрузка тренеров больше (30.09.2007, пользователь). Код игры (0x5A2EE0): оценка категории = ЛУЧШИЙ тренер, второй её не портит; а скорость роста
    умножается на (100 − нагрузка) %, нагрузка = CLUB+0x149 по категориям и делится на число тренеров."""
    whole = category_work()
    plan = {c: list(v) for c, v in plan.items()}
    free = [r["name"] for r in rows if not any(r["name"] in v for v in plan.values())]
    while free:
        c = max((c for c in CATS if c != "Goalkeeping"), key=lambda c: (whole[c] / len(plan[c]), -CATS.index(c)))
        who = max(free, key=lambda n: attrs[n].get(c, 0))
        plan[c].append(who)
        free.remove(who)
    return plan


def plan_coaches(top=2, dry=True):
    """Правило без ИИ: каждой категории — тренер, с которым сумма оценок клуба наибольшая (coach_search); остальным
    флаг категории снять. dry=True — только план (запись флагов — после найма 2+ тренеров)."""
    import staff_scout as SS
    rows = coach_assignments()
    # 15.12: точная оценка по категориям — код игры 0xBCCED0 (напр. удары = техника·4 + атака), eff = R·(0.5 + доля/200)
    # (0x5A2EE0); распределение — локальный поиск по сумме eff, любое число тренеров (coach_search.assign).
    import coach_search as CS
    attrs, rs = {}, []
    for r in rows:
        a, rating = CS.rating(M.u32(int(r["coach"], 16) - 0x34 + 0x2C))
        attrs[r["name"]] = dict(zip(CS.CATS, rating))
        rs.append(rating)
    names = [r["name"] for r in rows]
    combo = CS.assign(rs)[1]
    plan = {cat: [names[c]] for cat, c in zip(CS.CATS, combo)}
    plan = spare_coaches(plan, rows, attrs)
    now = {r["name"]: [bool(v) for v in r["flags"].values()] + [bool(v) for v in r["youth"]] for r in rows}
    want = {r["name"]: [r["name"] in plan[c] for c in CATS] * 2 for r in rows}
    if not dry and len(rows) > 1 and now != want:         # уже так — не переписываем
        for r in rows:
            e = int(r["entry"], 16)
            for i, cat in enumerate(CATS):
                on = bytes([1 if r["name"] in plan[cat] else 0])
                M.write(e + 4 + i, on)                 # основа
                M.write(e + 13 + i, on)                # молодёжь (16.09: все тренеры стояли на всех 9 категориях → 56% оценки)
        fmapi.log({"type": "decision", "text": "Тренеры распределены по категориям (правило: лучшие по атрибуту)",
                   "detail": "; ".join(f"{c}: {', '.join(v)}" for c, v in plan.items())})
    return {"coaches": attrs, "plan": plan, "applied": not dry and len(rows) > 1}


# ---- Свои расписания по позициям — штатно через интерфейс по API (14.12, замечание пользователя) ----
# Экран Training → Players: у каждого игрока TRAINING_POPUP_BUTTON (пункты: расписания + «New Schedule...» = −100).
# Создание: выбрать «New Schedule...» → EDIT_BOX_DIALOG → набрать имя клавишами (/key; раскладка системы русская →
# русские буквы по ЙЦУКЕН) → OK. Пользовательское расписание в списке — idx-байт 255. Назначение — выбор пункта.
_RU = dict(zip("йцукенгшщзхъфывапролджэячсмитьбю ", "QWERTYUIOP\xdb\xddASDFGHJKL\xba\xdeZXCVBNM\xbc\xbe "))


def _vk(ch):
    c = _RU.get(ch.lower(), ch.upper())
    return {"\xdb": 0xDB, "\xdd": 0xDD, "\xba": 0xBA, "\xde": 0xDE, "\xbc": 0xBC, "\xbe": 0xBE, " ": 0x20}.get(c, ord(c))


def open_players():
    import time
    if "TRAINING_SCREEN" not in U.current_screens():
        U.open_menu_link("Manager", "Training")
        U.wait(lambda: "TRAINING_SCREEN" in U.current_screens(), 3)
    elif _popups():                                   # уже на нужном разделе (01.03.2007: новичок стоил 25–46 с, половина — ожидания)
        return
    for k in range(4):                                # 07.04.2006: экран открылся, а дерева разделов ещё нет
        try:
            U.select_section("Players")
            break
        except LookupError:
            if k == 3:
                raise
            time.sleep(0.7)
    U.wait(_popups, 1.5)


def _popups():
    return [b for b in U.buttons(["TRAINING_POPUP_BUTTON"]) if b["abs"] != (0, 0)]


def create_schedule(name):
    """Новое расписание с именем (русские строчные буквы/пробел). Возвращает адрес нового TRAINING_SCHEDULE."""
    NAMES_FILE.unlink(missing_ok=True)                # имена программ сейчас изменятся
    import time
    open_players()
    before = {x["addr"] for x in schedules()}
    U.choose(_popups()[0]["addr"], "New Schedule...")
    time.sleep(1.5)
    if "EDIT_BOX_DIALOG" not in U.current_dialogs():
        raise RuntimeError("диалог имени не открылся")
    for _ in range(16):
        M.get("/key", vk="0x08")
    for ch in name:
        M.get("/key", vk=hex(_vk(ch)))
    time.sleep(0.4)
    ok = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "OK" and b["abs"] != (0, 0)]
    U.press_addr(ok[0]["addr"], None, f"OK: новое расписание «{name}»")
    time.sleep(1.5)
    new = [x for x in schedules() if x["addr"] not in before]
    fmapi.log({"type": "decision", "text": f"Тренировки: создано расписание «{name}»", "detail": str(new[:1])})
    return int(new[0]["addr"], 16) if new else None


def assign_by_popup(player_name, schedule_name):
    """Назначить игроку расписание штатно: выбрать пункт в его попапе (строка таблицы — по имени игрока)."""
    open_players()
    rows = [t for t in U.screen_texts(("TEXT", "CLICKABLE_TEXT")) if t[3] == player_name]
    if not rows:
        return False
    y = rows[0][0]
    pops = [b for b in _popups() if abs(b["abs"][1] - y) <= 6]
    if not pops:
        return False
    if pops[0].get("text") != schedule_name:
        U.choose(pops[0]["addr"], schedule_name)
    return True


# План v3 (14.12, пользователь: своё расписание на позицию; ЦЗ — защита/сила/отбор/атлетика; нападающим защита не нужна)
# 08.05.2007 (training_value.py): нагрузка та же, а упор — туда, где навыки позиции дороже: меньше Strength (ползунок весит 13, навыки дешёвые) и лишнего
# Attacking у форвардов, больше Aerobic, Tactics, Ball Control; центрбекам и вратарям немного Shooting — там Composure. Фланги (12.05): Crossing сидит в Set Pieces, ползунок весит 2 — почти даром.
# 21.07.2007 (training_safe.py): прежние программы давали мышечных травм в 5–7 раз больше общей (выносливость 17–19 и владение 18–20; у ЦЗ — ×7,3),
# травмировано было 23 % основы при 11 % в лиге. Те же 107–109 ч, почти та же польза в голах, мышцы — не выше ×2,4. Вратари: Goalkeeping 20 → 14 (пальцы).
# 30.09.2007 (пользователь): за сентябрь четверо из основы сломались на тренировках. Поиск training_safe при 98 ч: польза в голах
# та же (133 против 130), травм ×1,3 против ×2,1 к спокойной программе. Прежнее правило «верх Medium, 109 ч» этим заменено
# 22.12.2026 (пользователь): польза категорий — по весам ролей из формул
# полного движка (training_goals.table_roles), поиск training_safe --roles при 94–98 ч и пределах травм. Против прежних: польза выше у всех
# пяти групп (ЦЗ 24,7→25,2, крайние 19,2→19,9, центр 18,4→20,6, фланги 20,6→21,5, нападение 28,7→29,7), травм-дней ×1,2–1,6 → ×0,9–1,3
PLAN_V3 = {
    "CENTRE BACKS": {"Strength": 7, "Aerobic": 15, "Goalkeeping": 0, "Tactics": 20, "Ball Control": 0, "Defending": 19, "Attacking": 16, "Shooting": 5, "Set Pieces": 0},
    "WIDE DEFENCE": {"Strength": 7, "Aerobic": 14, "Goalkeeping": 0, "Tactics": 20, "Ball Control": 0, "Defending": 18, "Attacking": 19, "Shooting": 6, "Set Pieces": 2},
    "CENTRE MID": {"Strength": 7, "Aerobic": 9, "Goalkeeping": 0, "Tactics": 20, "Ball Control": 15, "Defending": 0, "Attacking": 20, "Shooting": 20, "Set Pieces": 0},
    "WINGER": {"Strength": 7, "Aerobic": 10, "Goalkeeping": 0, "Tactics": 20, "Ball Control": 13, "Defending": 0, "Attacking": 20, "Shooting": 20, "Set Pieces": 0},
    "ATTACKERS": {"Strength": 7, "Aerobic": 9, "Goalkeeping": 0, "Tactics": 20, "Ball Control": 20, "Defending": 0, "Attacking": 12, "Shooting": 20, "Set Pieces": 15},
    "KEEPERS": {"Strength": 5, "Aerobic": 10, "Goalkeeping": 14, "Tactics": 20, "Ball Control": 12, "Defending": 6, "Attacking": 0, "Shooting": 12, "Set Pieces": 8},
}
ROLE_SCHEDULE_V3 = {"GK": "KEEPERS", "DC": "CENTRE BACKS", "DL": "WIDE DEFENCE", "DR": "WIDE DEFENCE", "DMC": "CENTRE MID",
                    "MC": "CENTRE MID", "ML": "WINGER", "MR": "WINGER", "AMC": "ATTACKERS", "FC": "ATTACKERS",
                    "AMR": "WINGER", "AML": "WINGER", "WBR": "WIDE DEFENCE", "WBL": "WIDE DEFENCE"}
# 14.12 (аудит по карте категорий игры): ЦЗ Ball Control 8→14 и нападающим 13→16 — Heading растёт только от
# Ball Control; нападающим Tactics 11→15 (OffTheBall/Decisions/Anticipation).
# 14.12: имена латиницей — шрифт списка расписаний не показывает кириллицу (квадраты); переименовано
# записью строк той же длины (все копии UTF-16)
# исходные значения общих расписаний (до моих правок 14.12) — вернуть
DEFAULTS = {0: dict(zip(CATS, [11, 11, 0, 11, 11, 11, 11, 11, 11])),
            2: dict(zip(CATS, [7, 8, 0, 9, 9, 7, 7, 5, 5])),
            4: dict(zip(CATS, [10, 11, 0, 7, 10, 7, 7, 7, 3]))}


def schedule_by_name():
    """{имя: адрес} — имена из попапа игрока (пользовательские в памяти без имени, idx 255): порядок пунктов попапа =
    порядок списка расписаний."""
    import time
    open_players()
    pops = _popups()
    # 15.12: выбрано расписание без игроков / экран ещё строится (22.07.2006 — IndexError, пульт не обновлялся) →
    # перебрать расписания по порядку, пока не появятся игроки; между попытками — ждать
    for idx in ([2, 0] + list(range(len(schedules())))) if not pops else []:
        try:
            pops = _select(idx)
        except Exception:
            time.sleep(1.0)
        if pops:
            break
    if not pops:
        raise LookupError(f"нет попапов игроков на экране тренировок (экраны {U.current_screens()})")
    items = {v: n for n, v, _ in U.popup_items(pops[0]["addr"]) if v != 4294967196}      # номер пункта = номер расписания
    sch = schedules()
    names = [items.get(i, s["name"]) if s["addr"] else s["name"] for i, s in enumerate(sch)]
    json.dump({"key": [s["idx"] for s in sch], "names": names}, open(NAMES_FILE, "w", encoding="utf-8"), ensure_ascii=False)
    return {n: s["addr"] for n, s in zip(names, sch)}


NAMES_FILE = DATA / "schedule_names.json"


def names_from_memory():
    """{имя: адрес} без экрана: имена своих программ игра в памяти не подписывает → помним их с прошлого раза, пока список программ
    тот же. Нет памяти или список другой → None (тогда экран). 22.07.2006, пользователь."""
    try:
        d, sch = json.load(open(NAMES_FILE, encoding="utf-8")), schedules()
    except (OSError, ValueError):
        return None
    if d["key"] != [s["idx"] for s in sch] or len(set(d["names"])) != len(sch):
        return None
    return {n: s["addr"] for n, s in zip(d["names"], sch)}


def store_workload(p, plan, src):
    """15.12 (пользователь): нагрузка хранится в расписании отдельно (+0x18 s16, часы; +0x1A = 1), игра пересчитывает её сама только при движении ползунка (0x982DD0/0x982B10). Запись одних
    категорий оставляла старое число: FT показывали None (0), P/T и юниоры — Very Heavy (129–130) при расчётных 109."""
    M.write(p + 0x18, struct.pack("<h", min(130, hours(plan, src))) + b"\x01")


def setup_v3():
    """Создать недостающие расписания PLAN_V3, выставить ползунки, общие — вернуть к исходным."""
    have = schedule_by_name()
    for name in PLAN_V3:
        if name not in have:
            create_typed(name, 1) if name == "KEEPERS" else create_schedule(name)
    have = schedule_by_name()
    for name in PLAN_V3:                      # 14.12: масштаб до предела W (F/T), а не сырые значения
        p = int(have[name], 16)
        for k, v in scaled_plan(name, 0).items():
            M.write(p + 1 + CATS.index(k), bytes([v]))
        store_workload(p, scaled_plan(name, 0), 0)
    for idx, vals in DEFAULTS.items():
        set_schedule(idx, vals, "Тренировки v3: общее расписание — исходные значения")
    fmapi.log({"type": "decision", "text": "Тренировки v3: свои расписания по позициям",
               "detail": "; ".join(f"{n}: " + ", ".join(f"{k} {v}" for k, v in vals.items() if v) for n, vals in PLAN_V3.items())})
    return schedule_by_name()


def ensure_v3():
    """Каждого игрока — на расписание его позиции (номер = порядок в попапе); вратари — Goalkeepers (1).
    Попап игрока пишет то же поле (персона−0x74), что и здесь (проверено 14.12: Воронов → 11 «нападение»)."""
    import rating as R
    names = list(schedule_by_name())
    team = M.u32(M.u32(R.ES.find_club("FC Baranovichi") + 0x68))
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    fixes, moves = 0, []
    for ptr in M.team_players(team):
        q = R.ES.read_player(ptr, gd)
        role = line_role(R, q)
        want = names.index(ROLE_SCHEDULE_V3.get(role, "CENTRE MID"))
        cur = player_schedule(ptr)
        if cur != want:
            set_player_schedule(ptr, want, f"Тренировки v3: {q.get('name')} ({role}) → {names[want]}")
            fixes += 1
        moves.append({"name": q.get("name"), "role": role, "schedule": names[want], "from": cur, "to": want})
    json.dump({"plan": "v3", "schedules": {n: s["values"] for n, s in zip(names, schedules()) if s["addr"]}, "players": moves},
              open(DATA / "training.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return fixes


def delete_empty(keep=(), why="пустые программы тренировок (пользователь 15.12)"):
    """Удалить свои расписания, на которых нет ни одного игрока клуба. Training → Schedules → «Edit Schedules...» (у списка
    evid = 0: код события = id пункта 'edit') → EDIT_SCHEDULES_DIALOG: «Delete» (0x5B6890) ставит первый байт 0xFB записям
    рабочей копии (+0x1B0), «Ok» применяет и переставляет номера игроков. Возвращает удалённые имена."""
    NAMES_FILE.unlink(missing_ok=True)                # имена программ сейчас изменятся
    import time
    open_players()
    names = list(schedule_by_name())
    busy = {player_schedule(p) for p in _all_club_players()}
    drop = [i for i, n in enumerate(names) if i > 5 and i not in busy and n not in keep and not n.startswith("(пусто")]
    if not drop:
        return []
    was = {p: names[player_schedule(p)] for p in _all_club_players() if 0 <= player_schedule(p) < len(names)}
    b = next(b for b in U.buttons(["POPUP_BUTTON"]) if b.get("text") == "Schedules" and b["abs"] != (0, 0))["addr"]
    _, iid, it = next(x for x in U.popup_items(b) if x[0] == "Edit Schedules...")
    tr = U._traits_of(it, "id  ")
    U.fire_pvl(U.clone_pvl(M.u32(b + 0x144), {"evid": iid}, {"id  ": (iid, tr), "slct": (iid, tr)}), b)
    for _ in range(20):
        time.sleep(0.5)
        if U.screen_root()[0] == "EDIT_SCHEDULES_DIALOG":
            break
    else:
        raise RuntimeError("окно Edit Schedules не открылось")
    lst = M.u32(U.screen_root()[1] + 0x1B0)
    n = M.u32(lst + 8) & 0xFFFF
    rows = struct.unpack(f"<{n}I", M.mem(M.u32(lst + 4), 4 * n))
    bare = lambda x: x.replace(" (P/T)", "").replace(" (Yth)", "")
    bad = [i for i in drop if i >= n or not rows[i] or M.fm_string(rows[i] + 0xC) != bare(names[i])]
    btn = {b["text"]: b["addr"] for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") in ("Ok", "Cancel")}
    if n != len(names) or bad:                        # список окна не совпал с нашим — ничего не удаляем
        U.press_addr(btn["Cancel"], None, None)
        raise RuntimeError(f"список окна не совпал: {n} против {len(names)}, {bad}")
    for i in drop:
        M.write(rows[i], b"\xfb")
    U.press_addr(btn["Ok"], None, None)
    time.sleep(2.5)
    open_players()
    after = list(schedule_by_name())
    moved = [M.person_name(p) for p, nm in was.items() if after[player_schedule(p)] != nm]
    gone = [names[i] for i in drop if names[i] not in after]
    fmapi.log({"type": "alert" if moved else "decision", "text": f"Тренировки: удалено пустых программ {len(gone)}",
               "detail": f"{', '.join(gone)}; {why}" + (f"; СМЕНИЛАСЬ программа у: {moved}" if moved else "")})
    if moved or len(gone) != len(drop):
        raise RuntimeError(f"после удаления: сдвинулись {moved}, удалено {gone} из {[names[i] for i in drop]}")
    return gone


SELECT_SCHEDULE = 0x969A20      # TRAINING_SCHEDULES_PANEL: выбрать строку расписания (событие 'slsc'), thiscall(панель, номер)


def _panel():
    """15.12: панели нет (экран тренировок не тот вид / открыт не тот экран) → переоткрыть экран и искать снова;
    иначе понятная ошибка вместо «list index out of range» (пульт не обновлялся)."""
    import time
    for attempt in range(3):
        ps = [o for o in U.widgets("TRAINING_SCHEDULES_PANEL") or M.objects("TRAINING_SCHEDULES_PANEL")[0]
              if M.rtti(o) == ".?AVTRAINING_SCHEDULES_PANEL@@" and U._live_widget(o) and M.u32(o + 0x88) < 40]
        if ps:
            return ps[0]
        U.open_menu_link("Manager", "Training")
        time.sleep(2)
    raise LookupError(f"нет панели расписаний (экраны {U.current_screens()})")


_CLUB = {"at": 0, "p": []}


def _select(idx):
    """Строка расписания → попапы его игроков. Вызов игры синхронный: таблица перестроена к его возврату (замер 02.03.2007 — 0,06 с,
    дальше не менялась), поэтому ждём только нужное число строк; не сошлось (юниоры без строки) — прежние 1,2 с."""
    import time
    if time.time() - _CLUB["at"] > 20:                # 0,7 с; только для счёта строк, назначение берёт свежий список
        _CLUB.update(at=time.time(), p=_all_club_players())
    want = sum(player_schedule(p) == idx for p in _CLUB["p"])
    M.get("/call", fn=hex(SELECT_SCHEDULE), this=hex(_panel()), args=str(idx))
    U.wait(lambda: len(_popups()) == want, 1.2) if want else time.sleep(0.3)
    return sorted(_popups(), key=lambda b: b["abs"][1])


def _all_club_players():
    import rating as R
    c = R.ES.find_club("FC Baranovichi")
    arr, n = M.u32(c + 0x68), M.u32(c + 0x6C) & 0xFF
    out = []
    for i in range(min(n, 8)):
        t = M.u32(arr + 4 * i)
        if M.rtti(t) == ".?AVTEAM@@":
            out += M.team_players(t)
    return [p for p in out if not _away(p, c)]


def _away(p, club):
    """Отдан в аренду: в списках команды остаётся, а на экране тренировок его нет (05.02.2008: Бычковский → «строк 1 ≠ игроков 2»)."""
    try:
        vb = p + M.u32(M.u32(p + 4) + 4) + 4
        t = int(M.get("/call", ro=1, fn=hex(M.u32(M.u32(vb) + 0xFC)), this=hex(vb), args="")["ret"], 16)
        return bool(t) and M.u32(t + 0x38) != club
    except Exception:
        return False


# тип контракта → версия расписания (14.12: тип расписания должен совпадать с контрактом, иначе игра сбрасывает)
TYPE_OF_DEFAULT = {0: "FT", 1: "FT", 2: "PT", 3: "PT", 4: "YTH", 5: "YTH"}
TYPED_NAME = {"FT": {"CENTRE BACKS": "CENTRE BACKS", "WIDE DEFENCE": "WIDE DEFENCE", "CENTRE MID": "CENTRE MID",
                     "WINGER": "WINGER", "ATTACKERS": "ATTACKERS", "KEEPERS": "KEEPERS"},
              "PT": {"CENTRE BACKS": "CB PT (P/T)", "WIDE DEFENCE": "FB PT (P/T)", "CENTRE MID": "CM PT (P/T)",
                     "WINGER": "W PT (P/T)", "ATTACKERS": "ATT PT (P/T)", "KEEPERS": "GK PT (P/T)"},
              "YTH": {"CENTRE BACKS": "CB YTH (Yth)", "WIDE DEFENCE": "CB YTH (Yth)", "CENTRE MID": "CM YTH (Yth)",
                      "WINGER": "CM YTH (Yth)", "ATTACKERS": "ATT YTH (Yth)", "KEEPERS": "GK YTH (Yth)"}}
GK_OF_TYPE = {"FT": "Goalkeepers", "PT": "Goalkeepers (P/T)", "YTH": "Goalkeepers (Yth)"}


def contract_type(ptr, names):
    """Тип контракта: из data/contract_types.json (зафиксирован по стандартным расписаниям 14.12), иначе — по типу
    расписания, на котором игрок стоит (стандартное 0..5 или своё с суффиксом)."""
    try:                                              # 15.12: экран профиля (contracts.read_screen) свежее списка от 14.12
        kind = json.load(open(DATA / "contracts_screen.json", encoding="utf-8"))["players"].get(M.person_name(ptr), {}).get("kind")
        t = {"Full": "FT", "Part": "PT", "Yout": "YTH"}.get((kind or "")[:4])
        if t:
            return t
    except Exception:
        pass
    try:
        known = json.load(open(DATA / "contract_types.json", encoding="utf-8"))
        if M.person_name(ptr) in known:
            return known[M.person_name(ptr)]
    except Exception:
        pass
    cur = player_schedule(ptr)
    if cur in TYPE_OF_DEFAULT:
        return TYPE_OF_DEFAULT[cur]
    n = names[cur] if 0 <= cur < len(names) else ""
    return "PT" if "(P/T)" in n else "YTH" if "(Yth)" in n else "FT"


def target_schedule(R, ptr, names, gd):
    role = line_role(R, R.ES.read_player(ptr, gd))
    t = contract_type(ptr, names)
    if role == "GK" and TYPED_NAME[t]["KEEPERS"] not in names:     # своя программа ещё не создана (нет вратарей этого типа)
        return names.index(GK_OF_TYPE[t])
    want = TYPED_NAME[t][ROLE_SCHEDULE_V3.get(role, "CENTRE MID")]
    return names.index(want) if want in names else player_schedule(ptr)      # 06.03.2006: программа ещё не создана — пусть остаётся на своей


def ensure_values(have):
    """Ползунки своих программ против плана: не совпали — поставить (05.08.2007, пользователь: раньше после
    правки PLAN_V3 программы в игре менял человек). have — {имя: адрес} из schedule_by_name(). → [что исправлено]."""
    strip = lambda n: n.replace(" (P/T)", "").replace(" (Yth)", "")
    want = {n: scaled_plan(n, 0) for n in PLAN_V3} | {n: scaled_plan(b, src) for n, (b, src) in TYPED.items()}
    src_of, fixed = {n: src for n, (_, src) in TYPED.items()}, []
    for name, addr in have.items():
        n = strip(name)
        if n not in want or not addr:
            continue
        p, plan = int(addr, 16), want[n]
        if list(M.mem(p + 1, 9)) == [plan[c] for c in CATS]:
            continue
        for k, v in plan.items():
            M.write(p + 1 + CATS.index(k), bytes([v]))
        store_workload(p, plan, src_of.get(n, 0))
        fixed.append(n)
    if fixed:
        fmapi.log({"type": "decision", "text": f"Тренировки: программы приведены к плану — {len(fixed)}", "detail": ", ".join(fixed)})
    return fixed


def ensure_v3_typed(max_passes=3):
    """Для refresh_engine: если у кого-то из основы расписание не то (новичок, смена контракта) — штатно попапами
    (assign_v3_popups) до 0 переносов; пишет data/training.json для пульта. Возвращает число переносов."""
    import rating as R
    have = names_from_memory()
    if have is None:
        open_players()
        have = schedule_by_name()
    if missing(R, list(have)):                        # новая игра: сначала создать свои программы
        setup_typed()
        have = schedule_by_name()
    names = list(have)
    ensure_values(have)
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    first = M.team_players(M.u32(M.u32(R.ES.find_club("FC Baranovichi") + 0x68)))
    total = 0
    try:                                              # 25.09: Беспанский подписал полный, а расписание взяли частичное: данные были старые
        __import__("contracts").read_memory()
    except Exception:
        pass
    if any(player_schedule(p) != target_schedule(R, p, names, gd) for p in first):
        for _ in range(max_passes):
            n = len([x for x in assign_v3_popups() if x[1] != x[2]])
            total += n
            if n == 0 or all(player_schedule(p) == target_schedule(R, p, names, gd) for p in first):
                break
        import schedule_check                        # 23.09: проверка результата и алерт, а не вера на слово
        left = schedule_check.wrong()
        if left:
            fmapi.log({"type": "alert", "text": f"Тренировки: не на своём расписании {len(left)}",
                       "detail": "; ".join(f"{a}: {b}, нужно {c}" for a, b, c in left)})
    rows = []
    for p in first:
        q = R.ES.read_player(p, gd)
        rows.append({"name": q.get("name"), "role": line_role(R, q), "type": contract_type(p, names),
                     "schedule": names[player_schedule(p)], "line": ROLE_LINE.get(line_role(R, q), "MID")})
    sch = {n: s["values"] for n, s in zip(names, schedules()) if s["addr"]}
    json.dump({"plan": "v3 (свои расписания по позиции и типу контракта)", "schedules": sch, "players": rows,
               "workload": {n: workload(v) for n, v in sch.items()}},
              open(DATA / "training.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return total


# Тренировка новой позиции (14.12): экран Training → View «Position Training» → у строки игрока POSITION_TRAINING_POPUP
# с пунктами-битами: SW 2, D R 4, D L 8, D C 16, WB R 32?, WB L 64, DM 128, M R 256?, M L 512, M C 1024, AM R 2048?,
# AM L 4096, AM C 8192, ST 16384 ('-' = 0). Хранится в тренировочных данных игрока: массив +0x14 (+0x18 данные,
# +0x1C счётчик), элемент +4 short код, +0xA short прогресс.
def position_masks(ptr):
    """[(код, знание сейчас, в начале, дней на пункт)] — всё, что учил. Дней < 0: позицию бросили, и она забывается (06.07.2007)."""
    t = player_training(ptr)
    n, data = M.mem(t + 0x1C, 1)[0], M.u32(t + 0x18)
    return [struct.unpack("<H2xBBh", M.mem(M.u32(data + 4 * i) + 4, 8)) for i in range(n)]


def position_training(ptr):
    """Коды позиций, которые он учит сейчас (брошенные не считаем)."""
    return [c for c, _, _, days in position_masks(ptr) if days > 0]


def set_position_training(ptr, pos_label):
    """Выбрать игроку тренировку позиции штатно (попап). Строка — по порядку игроков его расписания, с проверкой."""
    import time
    open_players()
    names = list(schedule_by_name())
    src = player_schedule(ptr)
    _select(src)
    v = [b for b in U.buttons(["POPUP_BUTTON"]) if b.get("text") == "View" and b["abs"] != (0, 0)]
    if v:
        U.choose(v[0]["addr"], "Position Training")
        time.sleep(1.5)
    pops = sorted([b for b in U.buttons(["POSITION_TRAINING_POPUP"]) if b["abs"] != (0, 0)], key=lambda b: b["abs"][1])
    rows = [p for p in _all_club_players() if player_schedule(p) == src]
    before = {p: position_training(p) for p in rows}
    for k in ([rows.index(ptr)] if ptr in rows else []) + list(range(len(pops))):
        if k >= len(pops):
            continue
        U.choose(pops[k]["addr"], pos_label)
        changed = [p for p in rows if position_training(p) != before[p]]
        if changed == [ptr]:
            fmapi.log({"type": "decision", "text": f"Тренировка позиции: {M.person_name(ptr)} → {pos_label}"})
            return True
        for p in changed:                       # не тот — вернуть как было (первый пункт «-»)
            if not before[p]:
                U.choose(pops[k]["addr"], "-")
        before = {p: position_training(p) for p in rows}
    return False


ROLE_POS_LABEL = {"DL": "D L", "DR": "D R", "DC": "D C", "DMC": "DM", "MC": "M C", "ML": "M L", "MR": "M R",
                  "AMC": "AM C", "FC": "ST"}


def plan_position_training(apply=False):
    """Правило (14.12): для каждой красной позиции карты (pitch.json) — игрок ≤30 лет, не вратарь, без текущей тренировки
    позиции, НЕ родной на ней, с наибольшим приростом силы в роли, если станет родным: role_skill·(1 − (0.5+0.5·fam)).
    apply=True — назначить штатно (set_position_training)."""
    import rating as R
    pitch = json.load(open(DATA / "pitch.json", encoding="utf-8")) if (DATA / "pitch.json").exists() else {}
    red = [sl["role"] for sl in pitch.get("slots", []) if sl.get("color") == "red"]
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    first = M.team_players(M.u32(M.u32(R.ES.find_club("FC Baranovichi") + 0x68)))
    used, plan = set(), []
    occ = {}
    for sl in pitch.get("slots", []):
        occ.setdefault(sl["role"], []).append(sl.get("score") or sl.get("strength") or 0)
    for role in dict.fromkeys(red):
        best = None
        bar = min(occ.get(role, [0])) + 0.5          # 14.12: смысл — только если станет СИЛЬНЕЕ слабейшего в слоте
        for p in first:
            q = R.ES.read_player(p, gd)
            fam = R.familiarity(q["position_raw"], role)
            # 14.12: с нуля (fam 0.05) переучивать долго и ломает сильные роли (Чудук FC → ML, Сорочинский → MC) →
            # только уже знакомые с позицией (≥0.35); выбор — кто будет сильнее всех, став родным
            if (p in used or q.get("age", 99) > 30 or line_role(R, q) == "GK" or not 0.35 <= fam < 1.0
                    or position_training(p)):
                continue
            gain = R.role_skill(q["attrs"], role)
            if gain <= bar:
                continue
            if not best or gain > best[0]:
                best = (round(gain, 2), p, q["name"], round(fam, 2))
        if best:
            used.add(best[1])
            plan.append({"role": role, "player": best[2], "gain": best[0], "familiarity": best[3]})
            if apply:
                ok = set_position_training(best[1], ROLE_POS_LABEL.get(role, "M C"))
                plan[-1]["applied"] = ok
    return plan


def assign_direct():
    """Назначение попапами БЕЗ временного расписания (14.12): строки нижней таблицы = игроки клуба по порядку команд
    (основа, затем резерв), стоящие на выбранном расписании (как строит 0x5A2890). Обход с конца (удаление строки не
    сдвигает уже пройденные), после каждого выбора — проверка, что сменился именно ожидаемый игрок."""
    import rating as R
    open_players()
    names = list(schedule_by_name())
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    first = set(M.team_players(M.u32(M.u32(R.ES.find_club("FC Baranovichi") + 0x68))))
    club = _all_club_players()
    want = {p: target_schedule(R, p, names, gd) for p in first}
    log, problems = [], []
    for src in range(len(names)):
        rows = [p for p in club if player_schedule(p) == src]
        if not any(p in want and want[p] != src for p in rows):
            continue
        pops = _select(src)
        if len(pops) != len(rows):
            problems.append(f"{names[src]}: строк {len(pops)} ≠ игроков {len(rows)}")
            continue
        for k in range(len(rows) - 1, -1, -1):
            p = rows[k]
            if p not in want or want[p] == src:
                continue
            U.choose(pops[k]["addr"], names[want[p]])
            if player_schedule(p) != want[p]:
                problems.append(f"{M.person_name(p)}: строка {k} не его — остановка по {names[src]}")
                break
            log.append((M.person_name(p), names[src], names[want[p]]))
            pops = _select(src)
    fmapi.log({"type": "decision", "text": "Тренировки v3: назначение попапами (прямое)",
               "detail": "; ".join(f"{a}: {b} → {c}" for a, b, c in log) + (" | ПРОБЛЕМЫ: " + "; ".join(problems) if problems else "")})
    return log, problems


def _clear_temp(tmp, want, club, names):
    """Кто уже стоит на временном расписании (General) — расставить первыми. 23.09 (пользователь): игра
    ставит туда игрока после перехода на полный контракт, а назначение этот источник пропускало — и молчало."""
    log = []
    for _ in range(40):
        rows = [p for p in club if player_schedule(p) == tmp]           # строки таблицы — по порядку игроков клуба
        k = next((i for i, p in enumerate(rows) if want.get(p, tmp) != tmp), None)
        if k is None:
            break
        pops = _select(tmp)
        if len(pops) != len(rows):
            raise RuntimeError(f"{names[tmp]}: строк {len(pops)} ≠ игроков {len(rows)}")
        p = rows[k]
        U.choose(pops[k]["addr"], names[want[p]])
        if player_schedule(p) != want[p]:
            raise RuntimeError(f"{M.person_name(p)}: не встал на {names[want[p]]}")
        log.append((M.person_name(p), names[tmp], names[want[p]]))
    return log


def assign_v3_popups(temp="General", sources=None):
    """ШТАТНОЕ назначение (14.12: прямая запись номера при загрузке сейва сбрасывается, назначенное попапом — держится).
    Для каждого исходного расписания: попап k → перенести игрока во временное (пустое) расписание temp → по памяти
    понять, кто это → выбрать строку temp (там один попап) → поставить ему расписание его позиции (резерв — вернуть)."""
    import rating as R
    open_players()
    names = list(schedule_by_name())
    tmp = names.index(temp)
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    first = M.team_players(M.u32(M.u32(R.ES.find_club("FC Baranovichi") + 0x68)))
    want = {ptr: target_schedule(R, ptr, names, gd) for ptr in first}
    club = _all_club_players()
    log = _clear_temp(tmp, want, club, names)
    for src in (sources if sources is not None else range(len(names))):
        if src == tmp or not any(player_schedule(p) == src and want[p] != src for p in want):
            continue
        k = 0
        for _guard in range(60):
            pops = _select(src)
            if k >= len(pops):
                break
            before = {p: player_schedule(p) for p in club}
            U.choose(pops[k]["addr"], temp)
            moved = [p for p in club if player_schedule(p) == tmp and before[p] != tmp]
            if not moved:
                k += 1
                continue
            p = moved[0]
            target = want.get(p, src)                 # резерв/не наш состав — вернуть, где был
            one = _select(tmp)
            rows = [q for q in club if player_schedule(q) == tmp]      # 06.03.2006: в новой игре на «General» стоит и игрок дубля → ищем строку своего
            if len(one) != len(rows):
                raise RuntimeError(f"во временном «{temp}» {len(one)} строк ≠ игроков {len(rows)} — назначение остановлено")
            U.choose(one[rows.index(p)]["addr"], names[target])
            if player_schedule(p) != target:
                raise RuntimeError(f"{M.person_name(p)}: не встал на {names[target]}")
            log.append((M.person_name(p), names[src], names[target]))
            if target == src:
                k += 1
    moved = [f"{n}: {a} → {b}" for n, a, b in log if a != b]
    if moved:                                         # 23.09: раньше писали «назначены» и при нуле переносов
        fmapi.log({"type": "decision", "text": f"Тренировки: переставлено {len(moved)}", "detail": "; ".join(moved)})
    return log


def rename_schedule(old, new):
    """Переименовать (все копии строки UTF-16; длины равны). 14.12: так переведены имена на латиницу."""
    NAMES_FILE.unlink(missing_ok=True)                # имена программ сейчас изменятся
    assert len(old) == len(new)
    r = M.scan(hex_=old.encode("utf-16-le").hex(), limit=5000)   # 14.12: 60 не хватало — исходная копия не менялась
    hits = r[0] if isinstance(r, tuple) else r
    for h in hits:
        M.write(int(h, 16) if isinstance(h, str) else h, new.encode("utf-16-le"))
    return len(hits)


def create_typed(latin, source):
    """Расписание ТИПА source (2 — Part Time, 4 — Youth, 0 — Full Time): «New Schedule...» из попапа игрока этого
    расписания (тип = контракт игрока — проверено 14.12), имя — временное кириллическое той же длины → латиница."""
    import time
    open_players()
    pops = _select(source)
    if not pops:
        raise RuntimeError(f"в расписании {source} нет игроков — не из чего создать тип")
    # 14.12: уникальная буква на каждое создание — игра проверяет дубли по внутренней копии имени (её замена не задевает)
    letters = "абвгдежзиклмнопрстуфхцчшщэюя"
    placeholder = letters[len(schedules()) % len(letters)] * len(latin)
    before = set(schedule_by_name())
    pops = _select(source)
    U.choose(pops[0]["addr"], "New Schedule...")
    time.sleep(1.5)
    for _ in range(16):
        M.get("/key", vk="0x08")
    for ch in placeholder:
        M.get("/key", vk=hex(_vk(ch)))
    time.sleep(0.4)
    ok = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "OK" and b["abs"] != (0, 0)]
    U.press_addr(ok[0]["addr"], None, f"OK: расписание «{latin}» (тип {source})")
    time.sleep(1.5)
    # 15.12: при латинской раскладке вместо «ццццццц» напечаталось «wwwwwww» → имя берём то, что получилось
    made = [x for x in schedule_by_name() if x not in before and not x.startswith("(пусто")]
    made = [x.replace(" (P/T)", "").replace(" (Yth)", "") for x in made]
    if len(made) != 1 or len(made[0]) != len(latin):
        raise RuntimeError(f"создание «{latin}»: новое имя не распознано {made}")
    n = rename_schedule(made[0], latin)
    fmapi.log({"type": "decision", "text": f"Тренировки: создано «{latin}» (тип по расписанию {source})", "detail": f"копий имени {n}"})
    return n


# позиционные расписания по типам контракта: имя → (базовый план PLAN_V3, тип-источник)
TYPED = {"CB PT": ("CENTRE BACKS", 2), "FB PT": ("WIDE DEFENCE", 2), "CM PT": ("CENTRE MID", 2), "W PT": ("WINGER", 2),
         "ATT PT": ("ATTACKERS", 2), "CB YTH": ("CENTRE BACKS", 4), "CM YTH": ("CENTRE MID", 4),
         "ATT YTH": ("ATTACKERS", 4), "GK PT": ("KEEPERS", 3), "GK YTH": ("KEEPERS", 5)}


# 14.12 ФОРМУЛА (0x982EE0 загрузка расписания, 0xBD5E50 нагрузка): W = 13·(Str+Aer) + 5·(GK+Tac+BC+Def+Att+Sho) + 2·SP;
# P/T: W·2; Youth: ≈W·1.39 (0xF3C51C); часы = [0x015EA838]=240 · W / 1450; при загрузке, пока часы > [0x015EA83C]=130,
# игра снимает по 1 с последних категорий (сначала стандарты, удары…). Тип — первый байт своего расписания.
# ⇒ допустимое W: Full Time 785, Part Time 392, Youth ≈ 560.
W_MAX = {0: 785, 2: 392, 4: 560}


def workload(plan):
    return 13 * (plan["Strength"] + plan["Aerobic"]) + 2 * plan["Set Pieces"] + 5 * sum(
        plan[k] for k in ("Goalkeeping", "Tactics", "Ball Control", "Defending", "Attacking", "Shooting"))


# 15.12 (пользователь): подписи нагрузки игры (0x9676C0): часы
# 0 None, <25 Very Light, <70 Light, <110 Medium, <120 Heavy, ≤130 Very Heavy; часы = int(240·W·m/1450)
# (0xBD5E50: m = 1 Full Time, 2 Part Time, ≈1.39 Youth). Наши 123–128 ч были «Very Heavy» → цель 109 ч.
HOURS_TARGET = 98
TYPE_MULT = {0: 1.0, 1: 1.0, 2: 2.0, 3: 2.0, 4: 1.39, 5: 1.39}


def hours(plan, src=0):
    return int(240 * workload(plan) * TYPE_MULT.get(src, 1.0) / 1450)


RISK_MAX = 2.0             # предел множителя травм любого вида; «добивка» часов до 109 поднимала бедро у нападающих до 3,7 (Браво, август 2007)


def _risk(plan, src=0):
    """Наибольший множитель тренировочных травм по видам 1..8 (injury_risk, формула игры)."""
    import injury_risk as J
    c, h = [plan[k] for k in CATS], hours(plan, src)
    return max(J.multiplier(J.level(k, c), h) for k in range(1, 9))


def scaled_plan(base, src):
    """Форма PLAN_V3[base], масштаб — максимальный, при котором часы ≤ HOURS_TARGET (верх «Medium»); остаток — +1 в
    приоритетные категории (по величине в плане), ползунок ≤ 20."""
    plan = dict(PLAN_V3[base])
    if src == 0 and hours(plan, 0) <= HOURS_TARGET:      # план уже подобран под свои часы: растягивать его — снова поднимать риск
        return plan
    cap = max(RISK_MAX, _risk(plan, 0))
    best = None
    f = 2.0
    while f > 0.2:
        cand = {k: min(20, int(v * f)) for k, v in plan.items()}
        if hours(cand, src) <= HOURS_TARGET and _risk(cand, src) <= cap:
            best = cand
            break
        f -= 0.01
    best = best or {k: 0 for k in plan}
    safe = ["Tactics", "Set Pieces", "Attacking", "Shooting", "Defending", "Ball Control", "Goalkeeping", "Aerobic", "Strength"]      # остаток часов — туда, где меньше травм
    order = sorted((k for k in plan if plan[k] > 0), key=safe.index)
    grew = True
    while grew:
        grew = False
        for k in order:
            if best[k] < 20:
                t = {**best, k: best[k] + 1}
                if hours(t, src) <= HOURS_TARGET and _risk(t, src) <= max(RISK_MAX, _risk(best, src)):
                    best, grew = t, True
    return best



def missing(R, names):
    """Каких своих программ не хватает игрокам основы: {имя}."""
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    first = M.team_players(M.u32(M.u32(R.ES.find_club("FC Baranovichi") + 0x68)))
    out = set()
    for q in first:
        role = line_role(R, R.ES.read_player(q, gd))
        t = contract_type(q, names)
        if role != "GK":
            out.add(TYPED_NAME[t][ROLE_SCHEDULE_V3.get(role, "CENTRE MID")])
    key = tuple(sorted(out - set(names)))
    if key and key == _TRIED.get("key"):              # уже пробовали и не вышло — не создавать заново каждый день
        return set()
    _TRIED["key"] = key
    return set(key)


_TRIED = {}


def setup_typed():
    strip = lambda d: {k.replace(" (P/T)", "").replace(" (Yth)", ""): v for k, v in d.items()}
    import rating as R                                # 15.12: создаём только то, что нужно хотя бы одному игроку основы
    names = list(schedule_by_name())
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    first = M.team_players(M.u32(M.u32(R.ES.find_club("FC Baranovichi") + 0x68)))
    need = {TYPED_NAME[contract_type(q, names)][ROLE_SCHEDULE_V3.get(line_role(R, R.ES.read_player(q, gd)), "CENTRE MID")]
            .replace(" (P/T)", "").replace(" (Yth)", "") for q in first}
    full = {n: (n, 1 if n == "KEEPERS" else 0) for n in PLAN_V3}      # 06.03.2006: в новой игре нет и программ для полных контрактов
    for name, (_, src) in {**full, **TYPED}.items():
        if name in need and name not in strip(schedule_by_name()):
            try:
                create_typed(name, src)
            except RuntimeError as e:                 # нет ни одного игрока этого типа (напр. вратаря-юниора) — создадим, когда появится
                fmapi.log({"type": "system", "text": f"Расписание «{name}» пока не создано", "detail": str(e)[:150]})
    have = {k.replace(" (P/T)", "").replace(" (Yth)", ""): v for k, v in schedule_by_name().items()}   # игра дописывает тип
    for name, (base, src) in TYPED.items():
        if name not in have:
            continue
        p = int(have[name], 16)
        for k, v in scaled_plan(base, src).items():
            M.write(p + 1 + CATS.index(k), bytes([v]))
        store_workload(p, scaled_plan(base, src), src)
    return list(schedule_by_name())


def attr_snapshot():
    """Снимок атрибутов всех игроков (учёт развития: сравнение снимков раз в месяц) → data/attr_snapshots/<дата>.json."""
    import rating as R
    gd, pl = R.squad()
    d = DATA / "attr_snapshots"
    d.mkdir(exist_ok=True)
    snap = {p["name"]: {"age": p["age"], "ca": p.get("ca"), "pa": p.get("pa"), "attrs": p.get("attrs")} for p in pl}
    json.dump({"date": gd, "players": snap}, open(d / f"{gd}.json", "w", encoding="utf-8"), ensure_ascii=False)
    return gd, len(snap)


def development(prev_date=None):
    """Рост атрибутов с прошлого снимка: {игрок: {CA: +n, атрибут: +n…}}."""
    d = DATA / "attr_snapshots"
    files = sorted(d.glob("*.json")) if d.exists() else []
    if len(files) < 2:
        return {}
    a = json.load(open(files[0] if not prev_date else d / f"{prev_date}.json", encoding="utf-8"))
    b = json.load(open(files[-1], encoding="utf-8"))
    out = {}
    for n, pb in b["players"].items():
        pa = a["players"].get(n)
        if not pa:
            continue
        ch = {k: pb["attrs"][k] - pa["attrs"][k] for k in pb["attrs"] if pb["attrs"][k] != pa["attrs"].get(k)}
        if pb.get("ca") != pa.get("ca"):
            ch["CA"] = (pb.get("ca") or 0) - (pa.get("ca") or 0)
        if ch:
            out[n] = ch
    return {"from": a["date"], "to": b["date"], "changes": out}


# Ключевые атрибуты по линиям для контроля плана v2 (упор пользователя: мощь, выносливость, тактика, завершение)
LINE_KEYS = {
    "DEF": ["Strength", "Stamina", "Pace", "Tackling", "Marking", "Heading", "Positioning", "Decisions"],
    "MID": ["Strength", "Stamina", "WorkRate", "Passing", "Decisions", "Teamwork", "Positioning", "Technique"],
    "ATT": ["Strength", "Stamina", "Pace", "Finishing", "Composure", "OffTheBall", "Heading", "Technique"],
}


def development_by_line(prev_date=None):
    """Средний рост ключевых атрибутов по линиям (DEF/MID/ATT) между снимками → видно, работает ли план v2."""
    import rating as R
    dev = development(prev_date)
    if not dev:
        return {}
    gd, pl = R.squad()
    line_of = {p["name"]: ROLE_LINE.get(line_role(R, p), "MID") for p in pl}
    acc = {}
    for name, ch in dev["changes"].items():
        line = line_of.get(name)
        if line not in LINE_KEYS:
            continue
        for k in LINE_KEYS[line]:
            acc.setdefault(line, {}).setdefault(k, []).append(ch.get(k, 0))
    out = {line: {k: round(sum(v) / len(v), 2) for k, v in ks.items()} for line, ks in acc.items()}
    return {"from": dev["from"], "to": dev["to"], "by_line": out, "changes": dev["changes"]}


def monthly():
    """Раз в месяц (вызов из advance.refresh_engine): снимок атрибутов + рост по линиям → data/development.json."""
    d = DATA / "attr_snapshots"
    files = sorted(d.glob("*.json")) if d.exists() else []
    import rating as R
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    if files and (_iso(gd) - _iso(files[-1].stem)).days < 28:
        return None
    attr_snapshot()
    res = development_by_line()
    __import__("safe_json").dump(res, DATA / "development.json")
    if res:
        fmapi.log({"type": "review", "text": f"Развитие {res['from']}→{res['to']} (по линиям)",
                   "detail": "; ".join(f"{l}: " + ", ".join(f"{k} {v:+}" for k, v in ks.items()) for l, ks in res["by_line"].items())})
    return res


def _iso(x):
    import datetime
    return datetime.date.fromisoformat(str(x)[:10])


def apply_plan_v1():
    for idx, vals in PLAN_V1.items():
        set_schedule(idx, vals, why="Тренировки v1: упор на тактику, мяч, аэробику (центр и передачи — слабое место)")
    return schedules()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) > 1 and sys.argv[1] == "apply_v1":
        print("снимок атрибутов:", attr_snapshot())
        apply_plan_v1()
    elif len(sys.argv) > 1 and sys.argv[1] == "apply_v2":      # по линиям (решение пользователя 14.12)
        for m in apply_plan_v2():
            print(f"{str(m['name'])[:22]:22} {m['best']:3} {m['line']} {m['from']}→{m['to']}")
    elif len(sys.argv) > 1 and sys.argv[1] == "check_v2":      # держится ли привязка (игра может вернуть P/T → 2)
        import rating as R
        team = M.u32(M.u32(R.ES.find_club("FC Baranovichi") + 0x68))
        print([player_schedule(p) for p in M.team_players(team)])
    elif len(sys.argv) > 1 and sys.argv[1] == "dev":
        print(json.dumps(development(), ensure_ascii=False, indent=1)[:3000])
    if len(sys.argv) > 1 and sys.argv[1] == "set":
        set_schedule(int(sys.argv[2]), {a.split("=")[0]: int(a.split("=")[1]) for a in sys.argv[3:]}, why="Тренировки (вручную через API)")
    sch = schedules()
    json.dump({"schedules": sch, "development": development()}, open(DATA / "training.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    for s in sch:
        print(s["idx"], s["name"], s["values"])

# 14.12: ШТАТНАЯ установка ползунков (запись в список расписаний напрямую экран НЕ видит — у панели свой буфер +0x70).
# Обработчик панели TRAINING_SCHEDULE_PANEL (vt 0x1312C8C, слот +0x14 = 0x968860): событие 'PTxx' со свойством 'valu'
# → 0x9687A0 → 0x982DD0(буфер, категория, значение) → 0x968340 (обновление экрана, нагрузка).
PANEL_VT, PANEL_HANDLER = 0x1312C8C, 0x968860
SLIDER_EV = {"Strength": "PTst", "Aerobic": "PTqu", "Goalkeeping": "PTgk", "Tactics": "PTtc", "Ball Control": "PTbc",
             "Defending": "PTdf", "Attacking": "PTat", "Shooting": "PTsh", "Set Pieces": "PTsp"}


def _schedule_panel():
    # 14.12: живых панелей две, данные — у той, где байт типа буфера (+0x70) ≠ 0
    ps = [o for o in M.objects("TRAINING_SCHEDULE_PANEL")[0]
          if M.rtti(o) == ".?AVTRAINING_SCHEDULE_PANEL@@" and M.u32(o) == PANEL_VT and U._live_widget(o)]
    ps.sort(key=lambda o: M.mem(o + 0x70, 1)[0] == 0)
    return ps[0] if ps else None


def set_schedule_ui(name, values, why=""):
    """Выбрать расписание в списке и выставить ползунки событиями панели. Возвращает буфер панели после."""
    import time
    names = list(schedule_by_name())
    _select(names.index(name))
    time.sleep(0.6)
    panel = _schedule_panel()
    if not panel:
        raise RuntimeError("нет панели расписания")
    for c, v in values.items():
        ev = int.from_bytes(SLIDER_EV[c].encode(), "big")
        pv = U.make_pvl({"valu": int(v)})
        M.get("/call", fn=hex(PANEL_HANDLER), this=hex(panel), args=f"{ev:#x},{pv:#x}")
    got = dict(zip(CATS, M.mem(panel + 0x71, 9)))
    if why:
        fmapi.log({"type": "decision", "text": f"Тренировки: {name} → {values}", "detail": why})
    return got


def apply_v3_ui(why="план v3 по карте категорий игры, нагрузка до предела"):
    """14.12: ИСТИНА — канонический список (TRAINING_HUMAN_INFO+0x20); экран тренировок при открытии делает снимок
    (ещё 2 TRAINING_SCHEDULE_LIST), поэтому: запись в канон (setup_v3 + setup_typed) → уход с экрана и повторное
    открытие → сверка буфера панели для каждого расписания (что покажет игра)."""
    import time
    open_players()
    setup_v3()
    setup_typed()
    setup_v3()                                        # 15.12: создание расписания возвращает остальным копию экрана — записать ещё раз
    setup_typed()
    U.open_menu_link("Manager", "Scouting")
    time.sleep(1.5)
    open_players()
    names = list(schedule_by_name())
    strip = lambda n: n.replace(" (P/T)", "").replace(" (Yth)", "")
    jobs = {n: scaled_plan(n, 0) for n in PLAN_V3}
    for n in names:
        if strip(n) in TYPED:
            base, src = TYPED[strip(n)]
            jobs[n] = scaled_plan(base, src)
    res = {}
    for n, vals in jobs.items():
        _select(names.index(n))
        time.sleep(0.5)
        got = dict(zip(CATS, M.mem(_schedule_panel() + 0x71, 9)))
        shown = struct.unpack("<i", M.mem(M.u32(_schedule_panel() + 0xB4) + 0xBC, 4))[0]     # ползунок Workload на экране, часы
        res[n] = {"want": vals, "screen": got, "workload": shown, "ok": got == vals and 85 <= shown <= HOURS_TARGET}
    fmapi.log({"type": "decision", "text": "Тренировки v3 обновлены", "detail": why})
    return res
