"""Контракты своих игроков — детерминированно, без ИИ (запрос пользователя 14.12: перспективным — полный контракт
минимум на 2–3 года).

  python -I contracts.py plan        — кому продлевать и почему (data/contracts.json), ничего не делает
  python -I contracts.py renew NAME  — продлить одному (через окно контракта игры)

Правило v1: возраст ≤ 23 и (PA ≥ 75 или PA − CA ≥ 25) → нужен полный контракт до (текущий год + 3); продлевать, если
контракта нет в FULL_CONTRACT, он не Full Time или кончается раньше чем через 2 года.
Как (найдено 14.12): профиль своего игрока (fmui.open_person) → раздел Personal → кнопка «Offer Contract» (событие
'fary', панель 0x5F0100) → CONTRACT_OFFER_SCREEN: тип 'conc' (Full Time), срок 'lenc' (slct — индекс списка дат),
'offr' → YES. Значения списка срока читаются с экрана (popup «Contract Length»).
"""
import json
import re
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402
import rating as R  # noqa: E402

DATA = HERE.parent / "data"


SCREEN = DATA / "contracts_screen.json"


def read_screen(only=None):
    """15.12: ИСТИНА о контрактах — профиль → раздел «Transfer» (то, что показывает игра). Объекты FULL_CONTRACT в памяти
    оказались НЕ действующим контрактом (Свирков: память «Торпедо», 354 ед., до 2006 — экран $150/мес, до 30.11.2007;
    Сорочинский: память «Гомель» — экран аренда у «Динамо» Брест до 1.12.2006). ~4 с на игрока, раз в 25 дней."""
    import re
    gd, pl = R.squad(mode="fast")
    res = {}
    if only:                                          # 12.09: новичок — дочитать только его (полный обход 32 игроков ≈ 6 мин)
        old = json.load(open(SCREEN, encoding="utf-8"))
        gd, res = old["date"], old["players"]
        pl = [p for p in pl if p["name"] in only]
    for p in pl:
        try:
            U.open_person(struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0])
            time.sleep(1)
            U.select_section("Transfer")
            time.sleep(1)
            t = [x[3] for x in U.screen_texts(("TEXT", "CLICKABLE_TEXT", "TEXT_BUTTON")) if 130 < x[0] < 520 and x[1] > 170]
        except Exception as e:
            res[p["name"]] = {"error": str(e)[:80]}
            continue
        kind = next((x for x in t if x.endswith(" Contract")), None)
        wage = next((re.search(r"\$([\d,]+) per month", x) for x in t if "per month" in x), None)
        dates = [re.fullmatch(r"(\d+)\.(\d+)\.(\d{4})", x) for x in t]
        dates = [f"{int(d[3]):04}-{int(d[2]):02}-{int(d[1]):02}" for d in dates if d]
        r = {"kind": kind, "wage": int(wage[1].replace(",", "")) if wage else None, "end": dates[1] if len(dates) > 1 else None}
        r["end_year"] = int(r["end"][:4]) if r["end"] else None
        if kind == "Loan Contract":
            r["kind"], r["owner_pays"] = "LOAN_CONTRACT", next((x for x in t if "pay wages" in x), None)
        res[p["name"]] = r
    json.dump({"date": gd, "players": res}, open(SCREEN, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return res


KINDS = {0: "Part Time Contract", 1: "Full Time Contract", 2: "Youth Contract"}


_MEM = {"key": None, "at": 0.0, "res": None}
MEM_SEC = 180                                         # контракты меняются с новым днём игры; уволили или продали — меняется список имён


# Контракт +0x28 / +0x2C — причины недовольства (MEMORY_MAP). С любой из этих окно продления отвечает «not interested in renewing» при любом
# интересе к клубу (0x5924D8 → 0xB66FA0). 0x1 — хочет в клуб побольше (игра пересматривает), 0x10000 — просился уйти, ему отказали: у Мартинеса
# с 09.09.2012 так и не снялась. Перечитать причину — новый контракт, а его-то и не дают
NO_RENEW = (0x4012195, 0x40000077)


def read_memory():
    """Действующие контракты из памяти за ~0,5 с (пользователь 23.09).
    Персона (игрок + [[+4]+4] + 4): vfunc +0xFC → команда, vfunc +0x174(команда) → контракт С ЭТОЙ командой. Прежняя ошибка была в
    переборе всех FULL_CONTRACT подряд: у игрока их несколько, с прошлыми клубами. FULL_CONTRACT: +0x10 зарплата (ед. по $7,6 в месяц),
    +0x18/+0x1A начало, +0x20/+0x22 конец (день года, год), +0x3A тип (0 частичный, 1 полный, 2 юношеский). LOAN_CONTRACT — аренда."""
    import datetime
    gd, pl = R.squad(mode="fast", reserves=True)         # 16.12: и дубль — им тоже платим
    key = (gd, tuple(sorted(p["name"] for p in pl)))     # 21.02.2008: чтение занимает 7 с, а звали его около десяти работ на каждом обновлении
    if _MEM["key"] == key and time.time() - _MEM["at"] < MEM_SEC:
        return {n: dict(c) for n, c in _MEM["res"].items()}
    us = R.ES.find_club("FC Baranovichi")
    call = lambda vb, off, args="": int(M.get("/call", ro=1, fn=hex(M.u32(M.u32(vb) + off)), this=hex(vb), args=args)["ret"], 16)
    res = {}
    for p in pl:
        try:
            vb = p["ptr"] + M.u32(M.u32(p["ptr"] + 4) + 4) + 4
            team = call(vb, 0xFC)
            c = call(vb, 0x174, hex(team)) if team else 0
            if not c:
                res[p["name"]] = {"error": "контракта с нашей командой нет"}
                continue
            b, loan = M.mem(c, 0x40), M.rtti(c) == ".?AVLOAN_CONTRACT@@"
            day, year = struct.unpack_from("<2H", b, 0x20)
            end = (datetime.date(year, 1, 1) + datetime.timedelta(days=day)).isoformat() if 2000 < year < 2100 and day < 366 else None
            wage = round(struct.unpack_from("<i", b, 0x10)[0] * WAGE_UNIT / 5) * 5
            res[p["name"]] = {"kind": "LOAN_CONTRACT" if loan else KINDS.get(b[0x3A], f"тип {b[0x3A]}"), "wage": wage, "end": end,
                              "end_year": int(end[:4]) if end else None,
                              # 21.12.2026: Бака, Гомес (с 2011) — конец «1 янв 1900»: контракт без срока, не истекает
                              **({"open_end": True} if year == 1900 else {}),
                              **({"no_renew": True} if any(x & m for x, m in zip(struct.unpack_from("<2I", b, 0x28), NO_RENEW)) else {}),
                              # 22.12.2026: номер в заявке — байт +0x31 контракта, 255 — номера нет (сверено по экрану номеров 29.03.2016, 12 игроков)
                              "number": None if b[0x31] == 255 else b[0x31], "addr": c}
            if loan and M.u32(team + 0x38) != us:    # TEAM +0x38 — клуб: игрок отдан в аренду (20.01.2008: Бычковский в минском «Динамо» занимал наш потолок)
                res[p["name"]]["out"] = True
        except Exception as e:
            res[p["name"]] = {"error": str(e)[:80]}
    res = {n: c for n, c in res.items() if (n or "").strip()}      # 10.01.2010: битая запись с пустым именем роняла правила по фамилии
    json.dump({"date": gd, "players": res}, open(SCREEN, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if sum("error" in c for c in res.values()) <= len(res) // 10:        # неудачное чтение не запоминаем
        _MEM.update(key=key, at=time.time(), res={n: dict(c) for n, c in res.items()})
    return res


def our_contracts(max_age=25):
    """{имя: {kind, wage ($/мес), end, end_year}} — из памяти, каждый раз свежие; экран — только если память не ответила."""
    res = read_memory()
    if sum("error" in c for c in res.values()) > len(res) // 4:      # 12.05.2007: раньше обходили профили; теперь — тревога и то, что прочитано
        fmapi.log({"type": "alert", "text": "Контракты: память ответила не полностью", "detail": str([n for n, c in res.items() if "error" in c])[:200]})
    return {n: c for n, c in res.items() if c.get("kind")}


def _contracts_from_screen(max_age=25):
    """{имя: {kind, wage ($/мес), end, end_year}} с экрана (кэш max_age игровых дней; новичок в составе → перечитать)."""
    import datetime
    gd, pl = R.squad(mode="fast")
    if SCREEN.exists():
        d = json.load(open(SCREEN, encoding="utf-8"))
        age = (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(d["date"])).days
        if 0 <= age <= max_age:
            new = {p["name"] for p in pl} - set(d["players"])
            return {n: c for n, c in (read_screen(only=new) if new else d["players"]).items() if c.get("kind")}
    return {n: c for n, c in read_screen().items() if c.get("kind")}


DEPTH = {"GK": 2, "DC": 4, "DL": 2, "DR": 2, "DMC": 2, "MC": 4, "ML": 2, "MR": 2, "AMC": 2, "FC": 4}      # основа + замена
BENCH = 0.8        # годен на замену: текущий уровень не ниже 80 % медианы состава


def worth(pl):
    """15.12 (пользователь, о Кудаше). Прежнее правило
    отсекало его (61 против 72). Стоит полного контракта, если:
      основа — CA выше медианы;  запасной — CA ≥ 80 % медианы и по своей позиции (оценка движка: только нужные ей качества)
      входит в основу + замену;  перспектива — CA ≥ 80 % медианы, до 23 лет, потенциал выше медианы на 10+.
    → {имя: причина}. Арендованные место в глубине не занимают: уйдут."""
    cons = our_contracts()
    med = sorted(p.get("ca") or 0 for p in pl)[len(pl) // 2]
    own = [p for p in pl if (cons.get(p["name"]) or {}).get("kind") != "LOAN_CONTRACT"]
    out = {}
    for p in own:
        ca, pa, age, role = p.get("ca") or 0, p.get("pa") or 0, p.get("age") or 99, p.get("best_role")
        rank = 1 + sum(q["scores"][role] > p["scores"][role] for q in own) if role else 99
        if ca > med:
            out[p["name"]] = f"основа: уровень {ca} выше медианы {med}"
        elif ca >= BENCH * med and age <= 23 and pa >= med + 10:
            out[p["name"]] = f"перспектива: {age} лет, уровень {ca}, потенциал {pa}, {role} №{rank}"
        elif ca >= BENCH * med and rank <= DEPTH.get(role, 2):
            out[p["name"]] = f"запасной: {role} №{rank}, уровень {ca}"
    return out


NEAR_REP = 4000


def _while_willing(p, role):
    """01.01.2012: Мбома и Хассан в ноябре были согласны продлить, а через месяц интерес игры упал разом на 15 000. Скачок даёт репутация ИГРОКА (+0x0E):
    при 5 100–5 900 (клуб 3 409) он решает, что перерос нас, и не продлит уже никогда — так теряем Токалу, Ренатуса, Хорнби, Кёртиса (probe/rep_step.py).
    Звезду с репутацией от NEAR_REP, нужную составу, продлеваем за два года до конца, не дожидаясь последнего. Запрос у согласного мал ($0,8–1,6 тыс. в месяц)."""
    if (p.get("age") or 99) > 24 or (p.get("pa") or 0) < 170 or not p.get("ptr"):
        return False
    return struct.unpack("<h", M.mem(p["ptr"] + 0x0E, 2))[0] >= NEAR_REP


# После 21 года клубу с репутацией ниже 4 250 игрок даёт не больше 1,5 года (0x9B52D0), а узнав мир (мировая репутация +0x12 от ≈2 000,
# сборная даёт до 200 за сбор), отказывает вовсе: 26.03.2013 — все 21 отказник от 2 094, из согласных выше 1 805 один. Последний длинный контракт — в 20–21
LAST_LONG = 21


def _talents(pl, cons, year, gd=None):
    """04.05.2012 (probe/renew_gap.py): Салифу (19, 114/175, $262 тыс.) и Мохамед (18, 115/174, $273 тыс.) — контракт до ноября 2013-го, продлить
    согласны, а им не предлагали: в основу они выходят через 3–4 года, plan смотрел на два. Вырастет репутация — откажутся навсегда (_while_willing)
    и уйдут даром. Талант (value_audit.STAR_*) на полном контракте, что кончается раньше чем через два года, цена выше годовой зарплаты,
    не выставлен → продлеваем, пока согласен. → {имя: почему}"""
    import outgrown
    import transfer_list as TL
    import value_audit as VA
    out = {}
    for p in pl:
        c = cons.get(p["name"]) or {}
        if not (16 <= (p.get("age") or 99) <= VA.STAR_AGE and (p.get("pa") or 0) >= VA.STAR_PA) or not p.get("ptr"):
            continue
        if not str(c.get("kind")).startswith("Full Time") or not 1950 < (c.get("end_year") or 0) < year + (3 if LAST_LONG - 1 <= p["age"] <= LAST_LONG else 2):
            # 28.04.2013: Бат-Эрдэнэ (19, 148/180) и Абдуллахи (19, 147/187) — до 11.2016, согласны, а до порога (outgrown.room) им 130 и 572 очка:
            # через полгода не продлят уже никогда. До 21 года ещё дают лишний год — берём его. 10.05.2013: желанный срок — 2,5 года, принимают на
            # ступень больше (liked_years), то есть 3,5: пока такой конец не позже нынешнего, окно не открываем (с декабря сдвигается на год)
            if not (str(c.get("kind")).startswith("Full Time") and p["age"] <= LAST_LONG and year + 2 <= (c.get("end_year") or 0) < end_after(3.5, gd or f"{year}-01-01")
                    and 0 < outgrown.room(p["ptr"], p.get("ca")) < outgrown.NEAR):
                continue
            if not TL.on_sale(p) and not TL.by_request(p):
                out[p["name"]] = "вот-вот перерастёт клуб"
            continue
        if (p.get("value_gbp") or 0) * 1.9 > 12 * (c.get("wage") or 0) and not TL.on_sale(p) and not TL.by_request(p):
            out[p["name"]] = "талант на рост и продажу"
    return out


def plan():
    gd, pl = R.squad(reserves=True)                  # 16.12: дубль тоже; продлеваем только состав squad_plan, остальным контракт кончится — уйдут
    import squad_plan                                # 23.09: новый контракт — только двадцатке, бюджет не раздуваем
    sp = squad_plan.plan(pl, gd)
    good = {n: sp["keep"][n] for n in sp["keep"]}
    year = int(gd[:4])
    try:                                              # 01.02.2011: Мбома (21, 134/164) травмирован и не в плане, а через год — основа
        import value_audit as VA
        good |= {n: "растёт: " + ", ".join(v or "вне состава" for v in y) for n, y in VA.future(pl).items() if n not in good and "основа" in y[1:3]}
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Кто растёт в основу — не посчитано", "detail": repr(e)[:150]})
    cons = our_contracts()
    todo, poor = [], __import__("transfer_list").poor()
    tal = {}
    try:
        tal = {} if poor else {n: v for n, v in _talents(pl, cons, year, gd).items() if n not in good or v.startswith("вот-вот")}
        good |= {n: v for n, v in tal.items() if n not in good}
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Таланты на продление не посчитаны", "detail": repr(e)[:150]})
    for p in pl:
        pa, ca, age = p.get("pa") or 0, p.get("ca") or 0, p.get("age") or 99
        if p["name"] not in good:
            continue
        c = cons.get(p["name"])
        why = None
        if not c:
            if True:                                  # контракта в памяти нет — окно ради чтения не открываем, посмотрим в следующий раз
                continue
            pr = {}
            c = {"kind": pr.get("type"), "years_left": pr.get("years_left"), "paid": pr.get("paid")}
            if pr.get("type") != "Full Time":
                why = f"контракт {pr.get('type') or 'не найден'} — нужен полный"
            elif (pr.get("years_left") or 0) < 2:
                why = f"полный, но осталось {pr.get('years_left')} г."
        elif c["kind"] == "LOAN_CONTRACT":
            todo.append({"name": p["name"], "ptr": p.get("ptr"), "age": age, "ca": ca, "pa": pa, "contract": c, "renew": False,
                         "why": f"аренда до {c.get('end')} — продлить нельзя, только выкуп", "target_end": None})
            continue
        elif age < 16:
            why = None                                # взрослый контракт игра даёт с 16 лет
        elif not c["kind"].startswith("Full Time"):
            if not poor or _worthy(p, pl):
                why = f"контракт {c['kind']} — нужен полный ({good[p['name']]})"
            elif c.get("end_year") and 1950 < c["end_year"] and c["end_year"] - year < 1:      # обычным небогатый клуб оставляет частичный
                why = f"частичный кончается в {c['end_year']}"
        elif c.get("end_year") and c["end_year"] < 1950:
            why = "юношеский без даты окончания"
        elif c.get("open_end"):
            # 21.12.2026 (пользователь): Бака и Гомес с 2011 на контракте без срока (конец 1900) —
            # им положен обычный контракт со сроком по возрасту и зарплатой, которую они просят; откажутся — их право
            why = "контракт без срока — предлагаем обычный"
        elif c.get("end_year") and not poor and (p["name"] in tal or _while_willing(p, good[p["name"]]) and c["end_year"] - year < 3):
            why = f"кончается в {c['end_year']}, пока согласен"
        elif c.get("end_year") and c["end_year"] - year < (1 if poor or age >= 30 else 2):      # 23.06.2009: Демидчику и Пересу (32) — полные за 1,5 года до конца, фонд за потолок, обмен ради Мвамбы сорвался; после 30 ценность падает (prospects.FADE) — продлеваем в последний год      # 27.09.2006: Свиркову (34) продлили за год до конца, +$810 — место под выкуп пропало
            why = f"кончается в {c['end_year']}"
        todo.append({"name": p["name"], "ptr": p.get("ptr"), "age": age, "ca": ca, "pa": pa, "contract": c, "renew": bool(why),
                     "why": why or f"до {c.get('end_year') or '?'} — ок", "target_end": year + 3})
    todo.sort(key=lambda t: -_benefit(t))             # 02.09.2006: места в зарплатах на всех не хватит — сначала те, кому полный день даст больше
    json.dump({"date": gd, "players": todo}, open(DATA / "contracts.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return todo


def open_own_offer(name):
    """Профиль своего игрока → Personal → кнопка с событием 'fary' (Offer Contract)."""
    club = R.ES.find_club("FC Baranovichi")
    team = struct.unpack("<I", M.mem(M.u32(club + 0x68), 4))[0]
    pv = next(p for p in M.team_players(team) if M.person_name(p) == name)
    U.open_person(struct.unpack("<i", M.mem(pv + 0xEC, 4))[0])
    for sect in ("Personal", "Contract", "Transfer"):
        try:
            U.select_section(sect)
        except Exception:
            continue
        time.sleep(1.5)
        for b in U.buttons(None):
            if b["abs"] == (0, 0):
                continue
            for off, p in U.action_fields(b["addr"], span=0x200):
                if p.get("evid") == "fary":
                    U.press_addr(b["addr"], None, f"Offer Contract: {name}")
                    time.sleep(2.5)
                    return "CONTRACT_OFFER_SCREEN" in U.current_screens()
    return False


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) > 1 and sys.argv[1] == "plan":
        for t in plan():
            print(("ПРОДЛИТЬ " if t["renew"] else "ок       ") + f"{t['name']:22} {t['age']} CA {t['ca']} PA {t['pa']} — {t['why']}")
    elif len(sys.argv) > 2 and sys.argv[1] == "open":
        print(open_own_offer(sys.argv[2]))


# ---- Полный контракт своему игроку (найдено 14.12 на Кудаше, всё через API, без мыши) ----
WAGE_UNIT = 7.6           # $/мес за единицу поля зарплаты окна (+0x12B0): 56 ед. ≈ $425
BONUS_UNITS = 30          # поля бонусов +0x12BC/+0x12C4: 100 ед. ≈ $85 → 30 ≈ минимально требуемые $25
LENGTH_CODES = {0.5: 2, 1.5: 4, 2.5: 8, 3.5: 16, 4.5: 32}   # 18.12.2026: 4.5 — следующий бит (проверено окном контракта)   # байт срока +0x12B8 (одиночный бит) → лет от текущей даты


def _req(top):
    import re
    want = (re.search(r"(?:wants|is requesting|is demanding|would like) \$([\d,]+) per month", top)     # свои игроки (21.12.2026: + is demanding / would like — у тренеров встречались)
            or re.search(r"wages around \$([\d,]+)", top)                           # свободные агенты (14.12)
            or re.search(r"salary of \$([\d,]+) per month", top))      # 15.12 Кудаш: «demanding wages that match X's salary of $85»
    lim = re.search(r"wages up to \$([\d,]+)", top)
    clauses = [c for c, k in (("Appearance Fee", "Appearance fee"), ("Win Bonus", "Win bonus"), ("Goal Bonus", "Goal bonus"))
               if k in top]
    m = lambda x: int(x[1].replace(",", "")) if x else None
    return m(want), m(lim), clauses


def _top():
    return next((t[3] for t in U.screen_texts(("TEXT",)) if t[0] == 160), "")


NOT_WAGE = {}          # uid → прошлый отказ был не из-за зарплаты: сумму не поднимать
OFFERED_FT = {}        # uid → последняя предложенная сумма в этом процессе


def over_cap(uid, want):
    """Не выйдут ли зарплаты за потолок совета: сегодняшние + уже предложенные + этот контракт (у своего — только прибавка). → причина или None."""
    import transfers as T
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    room = T.free_room({k: v for k, v in sent.items() if k != str(uid)}, skip=uid)
    own = next((p["name"] for p in R.squad(mode="fast", reserves=True)[1] if struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0] == uid), None)
    more = want - ((read_memory().get(own) or {}).get("wage") or 0 if own else 0)
    if more <= 0 or more <= room:
        return None
    return f"в зарплатах свободно ${max(0, room):,.0f} в месяц, а нужно ещё ${more:,.0f} — сначала должен кто-то уйти"


BONUS = {"Appearance fee": 0x12BC, "Goal bonus": 0x12C0, "Win bonus": 0x12C4}      # поля окна, £


def _asked_bonuses(top):
    """«Also required: - Appearance fee of $240 (Board Maximum: $120)» → {премия: (просит $, предел совета $ или None)}"""
    import re
    # 20.05.2012 (probe/bonus_ask.py): от тысячи окно пишет «$1.2K» — читали $1, премия оставалась $190, и отказали все четверо (Заини, Салифу, Аль-Шеммари,
    # Ахмети); кому дали просимое (меньше $1 000) — согласились все семеро
    n = lambda x: round(float(x.rstrip("KM").replace(",", "")) * {"K": 1000, "M": 1_000_000}.get(x[-1], 1)) if x else None
    num = r"\$(\d[\d,]*(?:\.\d+)?[KM]?)"
    return {k: (n(m[1]), n(m[2])) for k in BONUS if (m := re.search(k + r" of " + num + r"(?: \(Board Maximum: " + num + r"\))?", top))}


def starts_month(uid, years):
    """Сколько матчей в месяц он в среднем начнёт за срок контракта: уровень игрока и нашей основы по годам. Премия за выход — тоже расход."""
    import prospects
    import scout as SC
    ca, pa = struct.unpack("<2h", M.mem(SC.by_uid(int(uid)) + 0x14, 4))
    grow, bar = club_growth()
    if not bar:
        return 3.5
    age, out = age_of(uid) or 30, []
    for k in range(int(years) + 1):
        bar += max(0, grow or 0) * SLOW ** k if k else 0
        gap = bar - prospects.future(ca, pa, age, years=k)
        out.append(3.5 if gap <= 5 else 1.5 if gap <= SPARE_GAP else 0.4)
    return sum(out) / len(out)


def _club_cap(name, gd):
    """Предел клуба, который держит уходящего даром в целях (price.top_cap), если он больше цены потерянной силы (outgrown.to_sell). → {...} или None"""
    try:
        import outgrown as O
        import price as PR
        gd_, sq = R.squad(reserves=True)
        p = next((q for q in sq if q["name"] == name), None)
        c = PR.top_cap(p) if p else None
        if not c:
            return None
        lost = next((x[1] for x in O.to_sell(sq, gd) if x[0] == name), None)
        return c if lost is not None and c["cap"] > max(0, lost) * O._point_usd() * O.MARGIN else None
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": f"Предел покупателя не прочитан: {name}", "detail": repr(e)[:150]})
        return None


def starts_real(uid, years):
    """starts_month, поправленный тем, сколько он играл в прошлом сезоне (value_audit): Ахмети — 17 матчей за сезон, а по уровню ждали 2,8 в месяц."""
    per = starts_month(uid, years)
    try:
        a = json.load(open(DATA / "value_audit.json", encoding="utf-8"))
        n = M.person_name(__import__("scout").by_uid(int(uid)))
        x = next((x for x in a["players"] if x["name"] == n), None)
        return per if x is None or x.get("games") is None else (per + x["games"] / SEASON_MONTHS) / 2
    except Exception:
        return per


SEASON_MONTHS = 9             # март–ноябрь
FEE_REFUSE = 500              # балл предложения ниже −500 — отказ (0x753B70)


def fee_weight(ask_usd, want):
    """Во сколько баллов игрок ценит £1 недоданной премии за выход (0xBD1960): 5 × доля, в которой он её просит от недельной зарплаты —
    0,1 (ключевой) … 2 (считает себя запасным). £1 недоданной недельной зарплаты — 1 балл. 19.03.2013: 12 предложений с заметно урезанной премией —
    12 отказов (Ахмети 8 раз), все с полной — подписаны."""
    r = (ask_usd / 1.9) / max(1.0, want / WAGE_UNIT)
    return 5 * (2.0 if r >= 1 else 0.5 if r >= 0.37 else 0.25 if r >= 0.17 else 0.1)


def asset_usd(t, gd):
    """Что теряем, если согласный уйдёт даром: оценка игры или RESALE_SHARE нашей цены через три года (prospects.worth_later) — что больше.
    19.03.2013: Ахмети (22, 146/172) — игра $163 тыс., по рынку $542 тыс.; по первой цене премию не платили и теряли его в ноябре."""
    usd = (__import__("outgrown").rows(gd).get(t["name"]) or {}).get("usd") or 0
    try:
        import market as K
        import prospects as P
        p = next((q for q in R.squad(mode="fast", reserves=True)[1] if q["name"] == t["name"]), None) or t
        in3 = P.future(t.get("ca") or 0, t.get("pa") or 0, t["age"] or 30, years=3)
        return max(usd, round(K.RESALE_SHARE * P.worth_later({"name": t["name"], "in3": round(in3), "pa": t.get("pa"), "age": t["age"], "role": p.get("best_role")})))
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": f"Цена игрока через три года не посчитана: {t['name']}", "detail": repr(e)[:150]})
        return usd


def _short(top):
    """Сколько $ премии за выход не хватит из-за предела совета. 01.04.2007 (Талль): игра (0xBD1960) множит нехватку на 5 × роль —
    у молодых до 10, то есть $1 недостающей премии как $10 зарплаты."""
    a = _asked_bonuses(top).get("Appearance fee")
    return max(0, a[0] - a[1]) if a and a[1] is not None else 0


def _is_talent(uid):
    """До 21 года и до потолка ещё от 25 пунктов."""
    try:
        import scout as SC
        pv = SC.by_uid(int(uid))
        ca, pa = struct.unpack("<2h", M.mem(pv + 0x14, 4))
        return pa - ca >= 25 and (age_of(uid) or 99) <= 21
    except Exception:
        return False


def _role_for_bonus(need):
    """Роль, при которой совет разрешает просимую премию и хватает предела зарплаты. → название или None (менять не надо)"""
    if _short(_top()) <= 10:
        return None
    rp = [b for b in U.buttons(["POPUP_BUTTON"]) if b["abs"] != (0, 0) and {"Key Player", "Rotation"} <= {t for t, _, _ in U.popup_items(b["addr"])}]
    if not rp:
        return None
    was, seen = rp[0].get("text"), []
    for role in [t for t, _, _ in U.popup_items(rp[0]["addr"])]:
        U.choose(rp[0]["addr"], role)
        time.sleep(0.8)
        _, lim, _ = _req(_top())
        seen.append((_short(_top()), role != was, role, lim or 0))
    ok = [x for x in seen if x[3] >= (need or 0)] or seen
    best = min(ok, key=lambda x: (x[0] > 10, x[0] if x[0] > 10 else 0, ("Hot Prospect", "First Team", "Key Player", "Rotation", "Youngster", "Backup").index(x[2]) if x[2] in
                                  ("Hot Prospect", "First Team", "Key Player", "Rotation", "Youngster", "Backup") else 9))
    U.choose(rp[0]["addr"], best[2])
    time.sleep(0.8)
    return best[2]


def _set_bonuses(w, fee_max=None):
    """Премии не ниже просимых (+5 %), но не выше предела совета; за выход — не выше fee_max ($). → что поправлено"""
    out = {}
    for k, (ask, most) in _asked_bonuses(_top()).items():
        if k == "Appearance fee" and fee_max is not None:
            most = fee_max if most is None else min(most, fee_max)
        have = struct.unpack("<i", M.mem(w + BONUS[k], 4))[0]
        want = -(-ask * 1.05 // 1.9)
        want = int(min(want, most // 1.9) if most is not None else want)
        if have < want:
            M.write(w + BONUS[k], struct.pack("<i", want))
            out[k] = round(want * 1.9)
    return out


FEE_FIELD = 0x12B4                                # «Signing On Fee», £ (обработчик 'sets' 0x4E5550)


def _by_fee(uid, want, years, least=False):
    """Запрос не влезает под потолок → меньшая зарплата и разовая выплата. → (зарплата, выплата £); нельзя — (запрос, 0).
    least — снизить зарплату, насколько даёт игра, даже если помещается."""
    import datetime
    import money_plan
    import transfers as T
    import wage_guess as G
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    room = T.free_room({k: v for k, v in sent.items() if k != str(uid)}, skip=uid)
    own = next((p["name"] for p in R.squad(mode="fast", reserves=True)[1] if struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0] == uid), None)
    room += (read_memory().get(own) or {}).get("wage") or 0 if own else 0
    today = datetime.date.fromisoformat(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
    if least:
        room = min(room, 1.03 * G.lowest(want, today, years))      # 3 % — на округление до единиц окна
        if room >= 0.95 * want:
            return want, 0
    s = G.split(want, room, today, years)
    if not s or s[1] * 1.9 > 0.1 * T.budget_usd()[1] or not money_plan.can_spend(cost_usd=s[1] * 1.9):
        return want, 0
    return s


def _worthy(me, pl):
    """Пятёрка сильнейших или молодой с большим запасом роста."""
    top = sorted((p["ca"] for p in pl), reverse=True)[:5]
    return me["ca"] >= top[-1] or (me.get("age") or 99) <= 21 and me["pa"] >= 85 and me["pa"] - me["ca"] >= 25


def _benefit(t):
    """Кому полный день нужнее: запас роста у молодых (тренируется вдвое больше часов) + сила сейчас."""
    grow = min(70, max(0, t["pa"] - t["ca"])) if (t["age"] or 99) <= 23 else 0
    return grow / 10 + t["ca"] / 20


KEEP_ROOM = 0.30      # доля потолка, которую продления не занимают: место под усиление в следующее окно


def spare_room():
    """Сколько $ в месяц можно отдать на полные контракты сейчас."""
    import transfer_list as TL
    import transfers as T
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    try:
        hold = __import__("keep_loans").reserve()     # выкуп сильного арендованного — в первую очередь
    except Exception:
        hold = 0
    return T.free_room(sent) - max(KEEP_ROOM * TL.budget()[1], hold)


# 27.09.2006: ждали 17 лет, а в Беларуси взрослые контракты бывают с 16 (145 таких игроков в базе, в 15 — ни одного; data/probe/youth_age.py) —
# Хлебосолов (69, потолок 111) ещё год был бы без защиты
ADULT_AGE = 16
YOUTH_PA, YOUTH_SHARE, MIN_PEOPLE = 85, 0.7, 28      # кому взрослый контракт: потолок, доля от медианы основы; меньше стольких людей в клубе не оставляем


def youth_first(send=True):
    """Наш сильный юниор на юношеском контракте — без защиты: его может забрать любой клуб. 20.10.2007: Хлебосолов (85, игрок основы) и Дашюк (75, потолок 131)
    получали $40, взрослый контракт стоит $76 в месяц, но первый не проходил «запас 25», а второго держал резерв под новичков (KEEP_ROOM).
    Здесь резерв не действует; нет места — отпускаем юниоров без будущего (потолок ниже swap_wages.HOPELESS) ровно на нужную сумму. → кому предложили"""
    import datetime
    import swap_wages as SW
    import transfer_list as TL
    import transfers as T
    import wage_ask as W
    gd, pl = R.squad(reserves=True)
    today, mem, sent = datetime.date.fromisoformat(gd), read_memory(), _sent()
    young = lambda p: (mem.get(p["name"]) or {}).get("kind") == "Youth Contract"
    grown = sorted(p["ca"] for p in pl if not young(p))
    med = grown[len(grown) // 2] if grown else 0
    fresh = lambda n: n in sent and 0 <= (today - datetime.date.fromisoformat(sent[n]["date"])).days <= 30
    # 11.10.2006: Хлебосолов подписал в 16, а взрослый контракт начнётся в день 17-летия (07.10.2007); до этого он «юношеский», но уже с датой
    # окончания (30.11.2011) — второй раз не предлагаем
    signed = lambda p: bool((mem.get(p["name"]) or {}).get("end"))
    todo = [p for p in pl if young(p) and not signed(p) and (p.get("age") or 0) >= ADULT_AGE and p["pa"] >= YOUTH_PA and p["ca"] >= YOUTH_SHARE * med and not fresh(p["name"])]
    if not todo:
        return []
    todo = [(p, W.ask(p["ptr"])) for p in sorted(todo, key=lambda p: -(p["ca"] + p["pa"]))]
    offers = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    room, people, done, gone = T.free_room(offers), len(pl), [], []
    try:                                          # воспитанников под квоту еврозаявки не отпускаем (squad_register.quota_need)
        quota = __import__("squad_register").quota_need(pl) if __import__("next_league").active() else set()
    except Exception:
        quota = set()
    spare = sorted((p for p in pl if p["name"] not in quota and young(p) and p["pa"] < SW.HOPELESS and p["ca"] < SW.GROWN and R.familiarity(p["position_raw"], "GK") < 0.7), key=lambda p: (p["pa"], p["ca"]))
    for p, ask in todo:
        if not ask:
            continue
        need = ask - mem[p["name"]]["wage"] + 5       # +5: округление окна
        out, gain = [], 0
        for q in spare:
            if room + gain >= need or people - len(out) <= MIN_PEOPLE:
                break
            out.append(q)
            gain += mem[q["name"]]["wage"]
        if room + gain < need:
            continue
        for q in out:
            spare.remove(q)
            gone.append(q["name"])
            if send and TL.release(q, 0, f"юниор без будущего (потолок {q['pa']}): место под взрослый контракт {p['name']}") is None:
                gain -= mem[q["name"]]["wage"]
        people, room = people - len(out), room + gain
        if room < need:
            continue
        room -= need
        if not send:
            done.append((p["name"], ask, [q["name"] for q in out]))
            continue
        if out:                                       # отпущенный уходит при смене дня: место появится завтра, тогда и предложим
            fmapi.log({"type": "decision", "text": f"Место под взрослый контракт: {p['name']}, ${ask} в месяц", "detail": f"отпущены юниоры без будущего: {', '.join(q['name'] for q in out)}; предложим на следующем обновлении"})
            continue
        uid = struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0]
        r = offer_full_time(uid, years=3.5, why=f"Взрослый контракт: {p['name']} ({p['age']}, CA {p['ca']}, PA {p['pa']}) был на юношеском, могли забрать", full=False)
        if r.get("over_budget") or r.get("error"):
            fmapi.log({"type": "alert", "text": f"Взрослый контракт {p['name']} не отправлен", "detail": str(r.get("error"))[:200]})
            if r.get("over_budget"):
                continue
        sent[p["name"]] = {"date": gd, "uid": uid, "result": {k: v for k, v in r.items() if k != "top"}}
        done.append(p["name"])
        __import__("safe_json").dump(sent, SENT)
    return done


def upgrade():
    """Между месячными проверками: появилось место в зарплатах (совет поднял потолок, кто-то ушёл) → полные контракты лучшим."""
    # 28.03.2008: с бюджетом Высшей ($31 тыс. > POOR_CAP) клуб перестал быть «небогатым», и эта работа молча выключилась — Карчаве полный
    # предлагали только раз в месяц (auto из refresh_engine). Место появилось — пробуем сразу, при любом бюджете
    only = not __import__("transfer_list").poor()      # 02.05.2008: богатому — между месячными проверками только звёзды (Сиверчук 29/101,
    if spare_room() < 100:                            # сверх резерва места нет — только будущим звёздам, если свободно хоть что-то (star)
        import transfers as T
        if T.free_room(json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}) < 100:
            return []
    return auto(max_offers=3, only_stars=only)       # Гонсалес 30/100 продлевались за год до конца — без пользы)


def worth_full(uid):
    """Наш игрок, которого держим на полном контракте: пятёрка сильнейших или молодой с большим запасом роста."""
    pl = R.squad(mode="fast", reserves=True)[1]
    me = next((p for p in pl if struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0] == uid), None)
    if not me:
        return False
    return _worthy(me, pl)


DEAL_ASK = 1.25       # 19.12.2026: клуб уже согласился — доводим сделку, если игрок просит до 1,25 нашей оценки (не отзываем; цель «сорванных» — 0)
OVER_ASK = 1.1        # просит чуть больше нашей оценки — берём: 12.02.2008 Гаши (118) просил $2 920 при пределе $2 900, и предложение отозвали из-за $20


EXTRA = 1.1          # надбавка хорошему игроку сверх его запроса


def club_growth():
    """Сколько единиц CA в год прибавляет наш XI — по data/growth.json (power) за последний год (не меньше полугода истории)."""
    import datetime
    try:
        g = json.load(open(DATA / "growth.json", encoding="utf-8"))
        ks = sorted(g)
        last = datetime.date.fromisoformat(ks[-1])
        old = [k for k in ks if (last - datetime.date.fromisoformat(k)).days >= 365] or ks
        days = (last - datetime.date.fromisoformat(old[-1])).days
        if days < 180:
            return None, g[ks[-1]]["power"]
        return (g[ks[-1]]["power"] - g[old[-1]]["power"]) * 365 / days, g[ks[-1]]["power"]
    except (OSError, ValueError, KeyError, IndexError):
        return None, None


def useful_years(pa):
    """Сколько лет игрок с потолком pa ещё дотягивает до уровня нашего XI, если клуб растёт как за последний год."""
    grow, level = club_growth()
    if not pa or not level:
        return None
    if pa <= level:
        return 0.0
    return (pa - level) / grow if grow and grow > 0 else None


OLD_FADE = 7               # уровня в год после 30: Браун 111→98 за 1,3 г., Гонсалес 111→90 за 2,8, Пиньеда 118→92 за 2,8, Рохас 109→74 за 2,8, Синев 101→91 за 2,5
SPARE_GAP = 12             # на столько уровень последнего нужного (22-го) ниже среднего XI
GROW_MIN = 10              # в марте 2008 рост за год был 1,3 (замер между сезонами), а за карьеру — 16 в год: Тимралиев (82/131) получил 4,5 года
SLOW = 0.7                 # рост клуба затухает: каждый следующий год — эта доля предыдущего
# 03.12.2013 (probe/bar22.py, 17 проверок с 2007 г.): «22-й = основа − 12, +10 в год» завышал планку всегда — на 11,8 через год и на 16 через два
# (с 2010 г.). Отсюда короткие контракты и бесплатный уход тех, кто ещё нужен (Мартинес 148 при 22-м ≈127). Лучшее на истории:
NEED_GAP, NEED_GROW, NEED_SLOW = 20, 3, 0.5      # 22-й = основа − 20, рост не меньше 3 в год, каждый год вдвое меньше: ошибка 2,9 вместо 11,8
RESALE = 2.5               # талант, которому до нашей основы не дорасти: срок, чтобы успеть продать


def seasons(age, ca, pa, level=None, grow=None):
    """22.12.2009 (пользователь): за карьеру выплаты отпущенным ≈$260 тыс., и почти
    все — тем, кого сами подписали дольше, чем они были нужны. → последний год вперёд (0–4), в котором игрок ещё сильнее нашего 22-го, при нынешнем
    росте клуба; 0 — только этот сезон. None — рост клуба неизвестен."""
    import prospects
    if level is None:
        grow, level = club_growth()
    if not level or not ca or not pa:
        return None
    last, bar = 0, level - NEED_GAP
    for k in range(1, 5):
        bar += max(NEED_GROW, grow or 0) * NEED_SLOW ** (k - 1)
        if prospects.future(ca, pa, age, years=k) - OLD_FADE * sum(age + y >= 30 for y in range(k)) >= bar:
            last = k
    return last


def term(age, pa=None, uid=None, ca=None, level=None, grow=None):
    """Срок нового контракта: по возрасту (term_by_age), но не дольше, чем игрок нам нужен (seasons)."""
    yrs = term_by_age(age, pa)
    try:
        if ca is None and uid is not None:
            ca, pa = struct.unpack("<2h", M.mem(__import__("scout").by_uid(int(uid)) + 0x14, 4))
        k = seasons(age or 30, ca, pa, level, grow)
    except Exception as e:
        print("term:", e)
        k = None
    if k is None:
        return yrs
    return min(yrs, max(k + 0.5, RESALE if (age or 30) <= 21 and pa - ca >= 25 else 1.5 if (age or 30) < 30 else 0.5))


def needed_term(t, years, yrs, gd):
    """24.11.2011: Мбома (22, 142/164) и Хассан (24, 144/173) — основа и через два года, согласны продлить, а срок по среднему росту клуба (seasons)
    выходил 1,5 года — до того же ноября 2012-го, что и сейчас: продление молча пропускали, и оба ушли бы даром. years — где игрок будет через
    0…AHEAD лет, если растут все наши (value_audit.future). Основа и через год-два → срок до последнего такого года, но не длиннее срока по возрасту.
    Прибавка к зарплате за весь срок — не больше его нынешней цены: её и теряем, если уйдёт даром. → (срок, потолок зарплаты или None)"""
    last = max((y for y, r in enumerate(years or []) if y and r == "основа"), default=0)
    age = t["age"] or 30
    if not last or age + last >= 30:
        return yrs, None
    longer = min(term_by_age(age), last + 0.5)
    if longer <= yrs:
        return yrs, None
    return longer, round((t["contract"].get("wage") or 0) + asset_usd(t, gd) / (12 * longer))


def term_by_age(age, pa=None):
    """18.12.2026 (пользователь): срок по возрасту — молодым и
    в расцвете длинный (зарплата фиксирована, игрок не уйдёт даром), после 30 — короткий (спад)."""
    age = age or 30
    yrs = 4.5 if age <= 23 else 3.5 if age <= 26 else 2.5 if age <= 29 else 1.5 if age <= 31 else 0.5      # коды окна: LENGTH_CODES
    # 11.08.2007 (пользователь): за 1,4 года отпущенным выплачено $102 тыс.; Кудаш (21, потолок 90) получил
    # 4,5 года по $1 005 в сентябре 2006, когда XI был 77, — через полгода XI прошёл 90, в июле 2007 выплата $55 тыс. Срок — не дольше,
    # чем на год вперёд: если XI при нынешнем росте клуба (growth.json, +30 в год) обгонит его потолок раньше чем через год — 1,5 года.
    # Таланты с запасом (Карчава 157, Шемена 147) — полный срок: их рост и цена при продаже держатся длинным контрактом
    # 03.12.2013: предел 1,5 года «потолок ниже среднего основы» снят — нужен ли игрок, считает seasons (сравнивает с 22-м, а не с основой)
    return yrs


def age_of(uid):
    try:
        import scout as SC
        import export_state as ES
        return ES.read_player(SC.by_uid(uid), ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))).get("age")
    except Exception:
        return None


HONEST_KEY, HONEST_FIRST = 11, 16      # место по силе в составе: в 11 лучших — Key Player, в 16 — First Team, ниже — не выше Rotation


def _honest_role(uid):
    """Самая высокая роль, которую честно обещать: место игрока по силе среди нашего состава (с ним). Ошибка чтения — «Key Player»
    (как было до правки)."""
    try:
        pv = __import__("scout").by_uid(uid)
        gd, pl = R.squad(mode="fast", reserves=True)
        st = lambda p: max((p.get("scores_ca") or p["scores"]).values())
        ours = {struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0]: st(p) for p in pl}
        if uid in ours:
            me = ours.pop(uid)
        else:
            q = R.ES.read_player(pv, gd)
            ca, pa = struct.unpack("<hh", M.mem(pv + 0x14, 4))
            q.update(ca=ca, pa=pa)
            me = max(R.ca_score(q, r) for r in R.ROLE_POS)
        place = 1 + sum(v > me for v in ours.values())
        return "Key Player" if place <= HONEST_KEY else "First Team" if place <= HONEST_FIRST else "Rotation"
    except Exception:
        return "Key Player"


def end_after(years, day):
    """Год, в ноябре которого кончится контракт на years лет, подписанный в день day."""
    return int(str(day)[:4]) + int(years) + (str(day)[5:7] == "12")


def _ours(uid):
    """Игрок уже в одной из наших команд."""
    import diagnose
    import export_state as E
    import scout
    pv = scout.by_uid(int(uid))
    return any(pv in (p, p - 0x10) or p == pv for t in diagnose.club_teams(E.find_club("FC Baranovichi")) for p in M.team_players(t))


LONG_TRY, KEY_NO_RISK = 12, 1.0      # на сколько месяцев длиннее желанного пробуем; кто усиливает основу на столько — тем не рискуем
SHORT_OK = 12                 # месяцев короче желанного ещё соглашаются: Премрл и Кошта (07.2012) хотели до 11.2014, подписали до 11.2013


def fit_years(years, uid, day, strict=False, bold=False):
    """Срок новичку — по дате, до которой он сам хочет (wage_ask.end). 11.08.2012, Костич (23, DC 167/183) хотел до 06.2015: отказал и от 4,5 года, и от
    1,5 (на 19 месяцев короче) — оба раза только из-за срока; штраф — квадрат разницы в месяцах (0x9B52D0). Наш срок длиннее желанного или короче больше чем
    на SHORT_OK → ближайший к желанному. strict (уже отказывал из-за срока) — всегда ближайший.
    bold (пользователь 11.08.2012) — просим до LONG_TRY месяцев сверх желанного, но не больше, чем
    нужно нам: Мэйтленд хотел 3,5, принял 4,5. Откажет — повтор на желанный срок. → (лет, желанная дата)"""
    import scout
    import wage_ask
    e = wage_ask.end(scout.by_uid(int(uid)))
    if not e:
        return years, None
    late = lambda y: (end_after(y, day) - e.year) * 12 + 11 - e.month      # на сколько месяцев наш конец (30 ноября) позже желанного
    if not strict and late(years) <= 0:                  # нам хватило бы короче — самый короткий, на который он ещё согласен
        return next((y for y in sorted(LENGTH_CODES) if y >= years and late(y) >= -SHORT_OK), years), e
    if bold and not strict:
        long = [y for y in LENGTH_CODES if y <= years and 0 < late(y) <= LONG_TRY]
        if long:
            return max(long), e
    return min(LENGTH_CODES, key=lambda y: (abs(late(y)), y)), e


def liked_years(years, code, old_end, day):
    """15.05.2012: свои отказывали из-за срока — Салифу и Аль-Шеммари («isn't happy with the duration»), Ахмети молча трижды с января: всем давали 4,5 года, а
    окно само ставит желанный срок (+0x12B8) — 2,5. Штраф игры — квадрат разницы в месяцах (0x9B52D0). Берём желанный срок; если он не длиннее нынешнего
    контракта — на ступень больше (Мэйтленд хотел 3,5, принял 4,5). → лет или None (продлевать пока нечего)."""
    steps = sorted(LENGTH_CODES)
    like = next((y for y, c in LENGTH_CODES.items() if c == code), None)
    if like is None or like >= years:
        return years
    if end_after(like, day) <= old_end:
        like = next((y for y in steps if y > like), like)
    return like if like <= years and end_after(like, day) > old_end else None


def _may_approach(uid):
    """Свободного зовём всегда; игрока с клубом — только если игра сама показывает в его профиле «Approach To Sign» (флаг 0x800 в
    PERSON_ACTIONS +0x58; нет, когда до конца контракта больше полугода или он уже договорился с другим)."""
    import scout as SC
    pv = SC.by_uid(uid)
    if not pv or pv in set(SC.free_agents()):
        return True
    a = U.screen_root()[1] + 0x1260
    U.wait(lambda: M.u32(a) == U.PERSON_ACTIONS_VT and M.u32(a + 0x58) & 0x800, 2.0, settle=0)      # меню строится не сразу
    ok = M.u32(a) == U.PERSON_ACTIONS_VT and bool(M.u32(a + 0x58) & 0x800)
    if not ok:
        fmapi.log({"type": "review", "text": f"Не зовём {M.person_name(pv)}: напрямую нельзя", "detail": "в профиле нет «Approach To Sign»: контракт долгий или уже договорился с другим клубом"})
    return ok


def offer_full_time(uid, years=3.5, why=None, send=True, good=False, opened=False, max_wage=None, push=False, full=None, thrifty=False, renew_end=None):
    """Профиль → окно контракта (signing.open_offer) → Full Time → обязательные пункты → зарплата = просимая (≤ лимита
    совета) → срок → отправка (staff_hire.send_offer). Возвращает условия; send=False — только подготовить и закрыть."""
    import signing as S
    import staff_hire as H
    if not opened and max_wage and send:              # 19.12.2026 (пользователь): Сантос —
        try:                                          # окно открыли, а он просит $6 000 при потолке $1 196. Запрос знаем заранее
            import scout as SC
            import wage_ask
            want0 = wage_ask.ask(SC.by_uid(uid))
            if want0 and want0 > max_wage * EXTRA * 1.05:
                return {"error": f"дорого заранее: попросит ~${want0:,}, для нас до ${round(max_wage):,}", "precheck": True}
        except Exception:
            pass
    if not renew_end and years > 0.5 and not _ours(uid):      # новичок: срок по его желанной дате (0,5 — нарочно короткий, на затычку)
        try:
            rec = (json.load(open(HERE.parent / "data" / "transfers_sent.json", encoding="utf-8"))).get(str(uid)) or {}
            y, e = fit_years(years, uid, H._today(), strict=bool(rec.get("len_refused")), bold=(rec.get("team_gain") or 0) < KEY_NO_RISK)
            if y != years:
                why, years = (why or f"Контракт: uid {uid}") + f"; срок {y} г. вместо {years}: сам хочет до {e}", y
        except Exception as x:
            __import__("fmapi").log({"type": "alert", "text": "Желанный срок игрока не прочитан", "detail": repr(x)[:150]})
    if not opened:                                    # 26.01: после согласия клуба контракт предлагают кнопкой письма — окно уже открыто
        U.open_person(uid)
        if not _ours(uid) and not _may_approach(uid):
            return {"uid": uid, "error": "игра не даёт звать напрямую: у него клуб и нет пункта «Approach To Sign»", "precheck": True}
        if not S.open_offer():
            return {"error": "окно контракта не открылось"}
    U.wait(lambda: _req(_top())[1], 2.5, settle=0)        # 02.04.2007: первое окно после другого экрана строится дольше — запрос читался пустым
    conc = [b for b in U.buttons(["POPUP_BUTTON"]) if b.get("text") in ("Part Time", "Full Time", "Youth", "Developmental")
            and b["abs"] != (0, 0)]
    kind0 = conc[0]["text"] if conc else None            # на каком типе окно открылось само — такой человек и хочет
    # небогатый клуб: тип контракта и сумма — какие просит игрок; полный — только хорошим (пользователь 08.03.2006)
    poor = __import__("transfer_list").poor() and not (worth_full(uid) if full is None else full)
    if conc and conc[0]["text"] != "Full Time" and not poor:       # 15.12: сначала тип — запрос зарплаты читаем уже для полного контракта
        U.choose(conc[0]["addr"], "Full Time")
        time.sleep(1.2)
    top = _top()
    want, lim, clauses = _req(top)
    # 21.12.2026: Кинг (15.02 и 22.02.2015) — «has indicated he is not interested in a move to Baranovichi», а мы предлагали от его нынешней
    # зарплаты ($900, $1 000) → отказы, «сорванные предложения». Не хочет к нам — предложения нет
    if not want and re.search(r"not (?:currently )?interested in a move", top):
        S._back()
        return {"uid": uid, "error": "не хочет к нам переходить", "refused": True, "no_move": True}
    if "limited what you are allowed to offer" in top:  # 22.05.2007: зарплаты выше бюджета совета → окно режет любую сумму до ~$75 (Хлебосолов, Воронов, Котюк отказались)
        S._back()
        return {"uid": uid, "error": "зарплаты выше бюджета совета — предложение срежут, ждём ухода лишних", "over_budget": True}
    want0 = want                                      # запрос игрока, до наших поправок
    __import__("transfers").remember_ask(uid, M.person_name(pv) if (pv := __import__("scout").by_uid(uid)) else str(uid), want)      # чтобы 120 дней не открывать его снова
    import wage_rule
    if poor:
        good = False
    elif want and wage_rule.wants_part(top, kind0):     # 25.09: запрос — за частичный; полный считаем по формуле игры
        want = min(lim or 10 ** 9, wage_rule.full_time(want, wage_rule.PLAYER_LINE))
    elif want and want < wage_rule.PLAYER_LINE * wage_rule.UNIT and uid not in {struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0] for p in R.squad(mode="fast", reserves=True)[1]}:
        # 06.05.2007: у чужих окно сразу открывается на Full Time и не говорит, что человек хочет частичный, — а отказ потом именно за это
        want = min(lim or 10 ** 9, wage_rule.full_time(want, wage_rule.PLAYER_LINE))
    # 11.05.2007: семеро отказались — цена полного контракта упиралась в предел совета ($1 100), а предел зависит от обещанной роли → роль повыше
    need = wage_rule.full_time(want0, wage_rule.PLAYER_LINE) if not poor and want0 and want0 < wage_rule.PLAYER_LINE * wage_rule.UNIT else (want0 or 0)
    if lim and need > lim:                            # 01.04.2007: игра помнит последнюю выбранную роль; с «Backup» (предел $800) отказались от десятков игроков
        rp = [b for b in U.buttons(["POPUP_BUTTON"]) if b["abs"] != (0, 0) and {"Key Player", "Rotation"} <= {t for t, _, _ in U.popup_items(b["addr"])}]
        was = rp[0].get("text") if rp else None
        have = {t for t, _, _ in U.popup_items(rp[0]["addr"])} if rp else set()      # 14.03.2006: взрослым «Hot Prospect» не предлагают — падало на первом же
        # 20.12.2026: 24.06.2014 Ковба (34 года, уровень 116, взят под квоту) получил обещание «Key Player» — только чтобы поднять предел
        # совета. Невыполненное обещание роли потом — недовольство. Роль не выше честной: по месту игрока в нашем составе по силе
        cap = _honest_role(uid)
        order = ("Hot Prospect", "First Team", "Key Player")
        role = was                                    # 20.12.2026: при честной «Rotation» подъёма нет — role оставался пустым (UnboundLocalError, 29.06.2014)
        # 24.03.2009: Построк (18, 101/156) и Сускович (19, 91/161) по три раза получали $525 — предел «Rotation» — и отказывались, прося от $630.
        # Молодому с большим запасом роста «Hot Prospect» — честная роль, и предел у неё выше
        top_role = order.index(cap) if cap in order else 0 if _is_talent(uid) else -1
        for role in [x for x in order if x in have and order.index(x) <= top_role]:
            U.choose(rp[0]["addr"], role)
            time.sleep(1.0)
            w2, l2, clauses = _req(_top())
            if l2 and l2 > lim:
                lim, want0 = l2, w2 or want0
                need = wage_rule.full_time(want0, wage_rule.PLAYER_LINE) if want0 < wage_rule.PLAYER_LINE * wage_rule.UNIT else want0
                want = min(lim, need)
            if l2 and l2 >= need:
                break
        why = (why or "") + f" (роль {role}, было {was}, предел ${lim})" if rp else why
    role = _role_for_bonus(want)
    if role:
        want, lim, clauses = _req(_top())[0] or want, _req(_top())[1] or lim, _req(_top())[2]
        why = (why or "") + f" (роль {role}: совет разрешает премию за выход)"
    if want:                                          # 20.12.2026: сверка прогноза wage_ask с запросом окна (Суприянто: $42 476 против $4 400)
        try:
            import scout as _SC
            import wage_ask as _WA
            _pv = _SC.by_uid(uid)
            _g = _WA.ask(_pv) if _pv else None
            with open(DATA / "wage_compare.jsonl", "a", encoding="utf-8") as _f:
                _f.write(json.dumps({"uid": uid, "name": M.person_name(_pv) if _pv else None, "date": R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)),
                                     "window_want": want, "board_limit": lim, "wage_ask": _g, "role": role}, ensure_ascii=False) + "\n")
        except Exception:
            pass
    if good and want:                                 #: не ниже средней зарплаты его роли
        avg = next((re.search(r"average wage for a .* is \$([\d,]+)", t[3]) for t in U.screen_texts(("TEXT",))
                    if "average wage for a" in t[3]), None)
        # 23.12.2026 (сорванное: Зеледон 15.02.2017 — просил $5 750, «средняя для роли» подняла до $16 000 при нашей цене $8 000 → отозвали):
        # подъём до средней — не выше нашей цены игрока (max_wage); сам запрос игрока не режем
        top_ok = max(want, round(max_wage)) if max_wage else 10 ** 9
        want = min(max(want, int(avg[1].replace(",", "")) if avg else want), lim or 10 ** 9, top_ok)
    if not want and lim and "resources to meet his demands" in top:      # 05.04.2007 (Браво): сумму не называет, клуб считает бедным
        tx = " ".join(t[3] for t in U.screen_texts(("TEXT",)))
        paid, avg = re.search(r"currently paid \$([\d,]+) per month", tx), re.search(r"average wage for a .*? is \$([\d,]+)", tx)
        paid, avg = (int(m[1].replace(",", "")) if m else None for m in (paid, avg))
        if paid and paid * 2.5 <= lim:                # у нас он получит в разы больше — предлагаем среднюю своей роли; иначе не по карману
            want = min(lim, max(avg or 0, round(paid * 2.5 / 25) * 25))
    later = not want and any("future at the club remains in the balance" in t[3] for t in U.screen_texts(("TEXT",)))
    if later:                                         # 30.01.2012 (Мусави): за него торгуется клуб — агент ждёт; не тревога, спросим через неделю
        fmapi.log({"type": "review", "text": "Контракт: игрок ждёт, чем кончится торг за него, — спросим через неделю", "detail": f"номер {uid}, предел ${lim}"})
    if not want and lim and max_wage and not later:   # 16.09.2006 (Сорочинский): сколько хочет — не прочитали → от его нынешней зарплаты
        import transfers as T
        tx = " ".join(t[3] for t in U.screen_texts(("TEXT",)))
        m = re.search(r"currently paid \$([\d,]+) per month", tx)
        rec = (json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}).get(str(uid)) or {}
        paid = int(m[1].replace(",", "")) if m else rec.get("paid") or 0
        if 0 < paid <= min(lim, max_wage):
            want = min(lim, round(max_wage), max(paid, round(paid * 1.1 / 25) * 25))
            fmapi.log({"type": "review", "text": f"Контракт: запрос не прочитан, предлагаем от нынешней зарплаты ${paid:,} → ${want:,}", "detail": tx[:600]})
        else:
            fmapi.log({"type": "alert", "text": "Контракт: запрос игрока не прочитан", "detail": f"предел ${lim}, нынешняя ${paid}; {tx[:600]}"})
    if good and want and max_wage and want * EXTRA <= max_wage:      # 18.12.2026, пользователь
        try:                                          # +10 % сверх запроса, если он для нас
            import transfers as T                     # стоит дороже этого (max_wage от ценности) и место в фонде есть
            room = T.free_room(json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}, skip=uid)
        except Exception:
            room = 0
        more = min(lim or 10 ** 9, round(want * EXTRA / 25) * 25)
        if more > want and room >= more:
            why = (why or "") + f" (+10 % сверх запроса ${want:,}: игрок для нас стоит до ${round(max_wage):,})"
            want = more
    if want:                                          # 25.09: за прошлую сумму уже отказал → на 60 % больше (Кудаш: $450 → $725)
        last = OFFERED_FT.get(str(uid)) or next((v["result"].get("want") for v in _sent().values()
                                                 if v.get("uid") == uid and isinstance(v.get("result"), dict)), None)
        if not last:                                  # 20.12.2026: Суприянто — отказ за $3 625, повтор 02.07.2013 снова $3 625: OFFERED_FT живёт до
            try:                                      # перезапуска прогона, а покупки пишутся в transfers.SENT (contract.want) — берём оттуда
                import transfers as _T
                rec = (json.load(open(_T.SENT, encoding="utf-8")) if _T.SENT.exists() else {}).get(str(uid)) or {}
                if rec.get("retried") or rec.get("over"):
                    last = rec.get("last_want") or (rec.get("contract") or {}).get("want")
            except Exception:
                pass
        if last and want <= last and not NOT_WAGE.pop(str(uid), None) and not renew_end:      # своему даём просимое целиком: прошлый отказ — не из-за зарплаты (Ахмети: 8 000 → 14 800)
            bumped = min(lim or 10 ** 9, round(last * 1.6 / 25) * 25)
            # 22.12.2026 (сорванное: Эстрела, 02.07.2016 — просил $6 750 при нашей цене $7 584, а «прошлое предложение» подняло до $12 750
            # и сделку отозвали): прибавка «за прошлый отказ» не должна выводить за нашу цену — тогда предлагаем его запрос как есть
            if not max_wage or bumped <= DEAL_ASK * max_wage or want > DEAL_ASK * max_wage:
                want = bumped
        OFFERED_FT[str(uid)] = want
    res = {"uid": uid, "want": want, "limit": lim, "clauses": clauses, "top": top[:200]}
    if push and want:                                 # 14.05.2007: уже отказал из-за денег — сразу верх: Courgey $945 → снова $930, K'Bidi $1 100 → снова $1 100
        # 24.12.2026 (17.02.2014, Костич, DC 183, основа +2,8): просил $55 000, а «верх» $38 114 (потолок 2012 года) срезал предложение ниже запроса — отказ
        want = min(lim or 10 ** 9, max(want, min(max_wage or 1500, max(round(want * 1.4), 1500))))
    if want and max_wage and want > (DEAL_ASK if opened else OVER_ASK) * max_wage:
        res["error"] = f"дорого: просит ${want:,} в месяц, для нас он стоит до ${round(max_wage):,}"
        S._back()
        return res
    fee = 0
    if want and over_cap(uid, want):                  # 18.03.2007: места под потолком нет, а на счету $426 тыс. → часть зарплаты разовой выплатой
        # 17.08.2007 (пользователь): просил $1 000, свободно $717 — на 2,5 года не сошлось на несколько долларов.
        # Чем короче контракт, тем большую часть зарплаты закрывает разовая выплата → берём самый длинный срок, при котором помещается
        for y in [years] + [x for x in (2.5, 1.5, 0.5) if x < years]:
            w, f = _by_fee(uid, want, y)
            if f:
                if y != years:
                    why = (why or "") + f" (срок {y} вместо {years}, чтобы уложиться в потолок)"
                want, fee, years = w, f, y
                break
    # 02.12.2006: на счету $274 000, а в зарплатах после двух новичков осталось $7. Разовая выплата стоит за весь срок те же деньги (+5 %), но не
    # занимает месячный потолок → небогатому клубу новичков берём с ней всегда (1 094 → 840, 874 → 670 на 2,5 года)
    if want and thrifty and not fee:
        w, f = _by_fee(uid, want, years, least=True)
        if f:
            want, fee = w, f
    over = over_cap(uid, want) if want else None      # 16.11.2007 (пользователь)
    if over:
        res.update(error=over, over_budget=True, want=want)      # 24.03.2008: запрос сохраняем — по нему star_reserve
        S._back()
        return res
    res["budget"] = next((t[3][:160] for t in U.screen_texts(("TEXT",)) if "overall wage budget" in t[3]), None)      # сверка: что сама игра считает свободным
    if not want and re.search(r"not (currently )?interested in renewing", res.get("top") or ""):
        # 20.12.2026: Михо и Мвапе 22.05.2013 — «просит None» оказалось отказом агента обсуждать продление (суммы в окне нет)
        res["error"] = "не хочет продлевать"
        res["refused"] = True
        S._back()
        return res
    if later and not want:
        res.update(error="ждёт исхода торга за него", later=True)
        S._back()
        return res
    if not want or (lim and want > lim):
        res["error"] = "запрос выше лимита совета или не прочитан"
        S._back()
        return res
    for c in clauses:
        add = [b for b in U.buttons(["POPUP_BUTTON"]) if b.get("text") == "Add" and b["abs"] != (0, 0)]
        if add:
            U.choose(add[0]["addr"], c)
            time.sleep(0.8)
    w = H._window()
    M.write(w + 0x12B0, struct.pack("<i", round(want / WAGE_UNIT)))
    if fee:
        M.write(w + FEE_FIELD, struct.pack("<i", fee))
        res.update(want=want, fee_usd=round(fee * 1.9))
        why = (why or f"Контракт: uid {uid}") + f" | зарплата ${want:,} + разовая выплата ${fee * 1.9:,.0f}"
    # бонусы не трогаем: по умолчанию окно ставит ≥ требуемого (14.12: Радьков требует явку $35 — 30 ед. ≈ $25 было бы мало)
    res["length_was"] = M.mem(w + 0x12B8, 1)[0]       # какой срок окно ставит само — сверка с желанным сроком игрока (0x9B52D0)
    if renew_end:
        y = liked_years(years, res["length_was"], renew_end, H._today())
        if y is None:
            res["error"] = f"желанный срок игрока не длиннее нынешнего контракта (до {renew_end})"
            S._back()
            return res
        if y != years:
            why, years = (why or "") + f"; срок {y} г. вместо {years}: столько хочет игрок", y
    H.set_length(w, LENGTH_CODES[years])
    # премия за выход от $1 000: своим — в пределах того, что он для нас стоит вместе с зарплатой; новичкам пока как раньше (отказов из-за неё нет)
    fee_max = None
    ask = (_asked_bonuses(_top()).get("Appearance fee") or (0,))[0]
    if ask >= 1000:
        fee_max = 190
        if renew_end:
            per = max(0.2, starts_real(uid, years))
            fee_max = None if not max_wage else max(190, round((max_wage * OVER_ASK - want) / per))
            if fee_max is not None and (ask - fee_max) / 1.9 * fee_weight(ask, want) > FEE_REFUSE:      # урезанную премию не примет — не предлагаем
                res.update(error=f"дорого: премия за выход ${ask:,} × {per:.1f} матча в месяц и зарплата ${want:,}, для нас до ${round(max_wage):,}", dear=True, fee_ask=ask)
                S._back()
                return res
            why = (why or "") + f"; премия за выход: просит ${ask:,}, ждём {per:.1f} матча в месяц" + (f", предел ${fee_max:,}" if fee_max is not None else "")
    up = _set_bonuses(w, fee_max)
    if up:
        H.set_length(w, LENGTH_CODES[years])           # пересобрать окно с новыми премиями
    res.update({"bonuses": {k: round(struct.unpack("<i", M.mem(w + o, 4))[0] * 1.9) for k, o in BONUS.items()}, "bonus_up": up, "short": _short(_top())})
    res.update({"type": M.mem(w + 0x12AF, 1)[0], "wage_units": struct.unpack("<i", M.mem(w + 0x12B0, 4))[0],
                "length_code": M.mem(w + 0x12B8, 1)[0]})
    try:                                              # 20.12.2026: Умаров ($16 000) и Суприянто ($4 850 при запросе $4 400) отказали «мала зарплата» —
        shown = next((b["text"] for b in U.buttons(["POPUP_BUTTON"]) if (b.get("text") or "").endswith("p/m") and b["abs"] != (0, 0)), None)
        res["wage_screen"] = shown                    # сверка WAGE_UNIT: что окно показывает после записи
        why = (why or "") + f" | в окне: {shown}, ед. {res['wage_units']}"
    except Exception:
        pass
    if not send:
        S._back()
        return res
    res["sent"] = H.send_offer(why or f"Контракт: uid {uid} — полный, ${want}/мес, {years} г.")
    if not (res["sent"] or {}).get("error"):
        import scout as SC
        import transfers as T
        pv = SC.by_uid(uid)
        T.promise(uid, M.person_name(pv) if pv else str(uid), want)
    return res


def probe(uid):
    """Условия текущего контракта через окно (ничего не отправляет): тип (Part Time/Full Time/Youth…) и сколько лет
    осталось («currently has N years remaining … paid $X»). 14.12: у части игроков (Кудаш, Пюзына, Чудук, Гицелев,
    Хлебосолов) нет объекта FULL_CONTRACT — где хранится их контракт, неизвестно → узнаём через окно."""
    import re
    import signing as S
    U.open_person(uid)
    if not S.open_offer():
        return {"error": "окно контракта не открылось"}
    texts = [t[3] for t in U.screen_texts(("TEXT",)) if t[1] > 170]
    conc = next((b["text"] for b in U.buttons(["POPUP_BUTTON"]) if b.get("text") in
                 ("Part Time", "Full Time", "Youth", "Developmental") and b["abs"] != (0, 0)), None)
    joined = " ".join(texts)
    yrs = re.search(r"has (\d+|one|two|three|four|five) years? remaining", joined)
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
    paid = re.search(r"paid \$([\d,]+) per month", joined)
    S._back()
    return {"type": conc, "years_left": (int(yrs[1]) if yrs[1].isdigit() else words[yrs[1]]) if yrs else None,
            "paid": int(paid[1].replace(",", "")) if paid else None}


SENT = DATA / "contracts_sent.json"


def _sent():
    try:
        return json.load(open(SENT, encoding="utf-8"))
    except Exception:
        return {}


SUB_SHARE = 0.05             # запасному — не больше 1/20 фонда: в первой команде 20–22 человека


STAR_AGE, STAR_OVER = 21, 15      # будущая звезда: не старше; потолок выше середины основы на столько


def star(t, mid):
    """28.04.2007: Карчава (18, 95/157) и Шемена (20, 86/147) на частичных контрактах тренируются вдвое меньше, а полные ждали резерва под новичков
    (30 % фонда), которого при выбранном потолке не бывает никогда. Рост таких нужнее ещё одного новичка → резерв на них не действует."""
    return (t["age"] or 99) <= STAR_AGE and (t["pa"] or 0) >= mid + STAR_OVER and (t["pa"] or 0) - (t["ca"] or 0) >= 15


def star_reserve():
    """Сколько $ в месяц держать под полные контракты будущих звёзд: новичкам (willing.sign, market) это место не отдаём. 09.06.2007: до полного
    Карчаве не хватает $605, Шемене $560; уйдёт Кудаш ($1 005) — место забрал бы первый же новичок летнего окна."""
    import wage_ask as W
    import wage_rule
    import squad_plan
    gd, pl = R.squad(reserves=True)
    mem, keep = read_memory(), squad_plan.plan(pl, gd)["keep"]
    best = sorted((p["ca"] for p in pl), reverse=True)[:11]
    mid, need = best[len(best) // 2] if best else 0, 0
    for p in pl:
        c = mem.get(p["name"]) or {}
        if p["name"] in keep and c.get("kind") == "Part Time Contract" and star(p, mid):
            ask = W.ask(p["ptr"]) or c.get("wage") or 0
            # 24.03.2008: модель дала Карчаве $940 за полный (+$575), под это и держали место, а окно контракта — «выше бюджета»
            # при свободных $617. Настоящий запрос из окна (contracts_sent) больше модели → берём больший
            real = ((_sent().get(p["name"]) or {}).get("result") or {}).get("want") or 0
            need += max(0, max(wage_rule.full_time(ask, wage_rule.PLAYER_LINE), real) - (c.get("wage") or 0))
    return need


LAST_DAYS = 60                # до конца контракта меньше — согласие спрашиваем заново перед каждым заходом, а не из недельного опроса
LAST_EVERY = 5                # в эти дни заходим раз в столько дней, а не раз в месяц


def ending(today):
    """28.11.2012: за два дня до конца контрактов Очоа (DC 146, основа), Вальехос и Черноруков уже были согласны, а скрипт помнил отказы от 22.11
    и 03.11 и ждал месячной проверки. Интерес меняется за дни. → (кто сейчас согласен, кто откажет) — среди всех в клубе, чей контракт кончается за LAST_DAYS"""
    import datetime
    import willing as W
    mem = read_memory()
    end = {p["name"]: (mem.get(p["name"]) or {}).get("end") or "" for p in R.squad(reserves=True)[1]}
    soon = [p for p in R.squad(reserves=True)[1] if (p.get("age") or 0) >= 18 and end[p["name"]][:4] > "1950" and (mem[p["name"]].get("kind") != "LOAN_CONTRACT")
            and 0 <= (datetime.date.fromisoformat(end[p["name"]][:10]) - today).days <= LAST_DAYS]
    yes, no = set(), set()
    for t, i in zip(soon, W.ask([t["ptr"] for t in soon]) if soon else []):
        if i is not None:
            (yes if i >= W.MIN_INTEREST and not mem[t["name"]].get("no_renew") else no).add(t["name"])
    return yes, no


SELL_AGE, SELL_SHARE, SELL_MONTHS, SELL_YEARS = 26, 0.5, 18, 2.5      # продление ради продажи: возраст, доля цены (продадим не всякого), сколько платим до продажи, срок


def for_sale(p, wage):
    """29.11.2012: Черноруков (GK, 23, 148/159) сам просит $3 900 до 2015 года, а отпускали даром: через год он вне состава. Такой с контрактом стоит
    ≈$220 тыс. (price.market_usd), лишних с контрактом у нас покупали: Тамир $550 тыс., Фири $850 тыс., Потапов $275 тыс., Дурдевич $375 тыс.
    Не нужен нам, но молод и согласен → продлеваем, если половина цены покрывает зарплату за SELL_MONTHS месяцев. → (срок, потолок зарплаты) или None"""
    import price
    if (p.get("age") or 99) > SELL_AGE:
        return None
    top = price.market_usd(p.get("ca") or 0, p.get("pa") or 0, p["age"]) * SELL_SHARE / SELL_MONTHS
    return (SELL_YEARS, round(top)) if top >= 1.1 * (wage or 0) > 0 else None


def last_call():
    """Последние LAST_DAYS дней контрактов: раз в LAST_EVERY дней предлагаем продление тем, кто нужен и сейчас согласен."""
    import datetime
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    today = datetime.date.fromisoformat(gd)
    stamp = DATA / "last_call.json"
    try:
        if 0 <= (today - datetime.date.fromisoformat(json.load(open(stamp, encoding="utf-8"))["date"])).days < LAST_EVERY:
            return []
    except (OSError, ValueError, KeyError):
        pass
    __import__("safe_json").dump({"date": gd}, stamp)
    ends = [c.get("end") for c in read_memory().values() if (c.get("end") or "")[:4] > "1950"]
    if not any(0 <= (datetime.date.fromisoformat(e[:10]) - today).days <= LAST_DAYS for e in ends):
        return []
    return auto(only_ending=True)


def auto(max_offers=3, only_stars=False, only_ending=False):
    """Правило перспективных (пользователь 14.12: полный контракт, минимум 2–3 года), без ИИ: plan() → кому нужно
    продление и кому ещё не отправляли (или отправляли > 30 игровых дней назад без результата) → offer_full_time.
    Вызывается раз в месяц из advance.refresh_engine. Отправленные — data/contracts_sent.json."""
    import datetime
    import fmapi                                      # одно на всю функцию: импорт внутри условия ронял «Не продлеваем» (28.11.2012)
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    today = datetime.date.fromisoformat(gd)
    sent = _sent()
    done = []
    poor = __import__("transfer_list").poor()
    try:                                              # 27.03.2009: Теку дали полный контракт ($1 414) на место, освобождённое под Стевановича
        import transfers as T                         # (Дурнев уволен за $30 000) — обмен сорвался. Пока место держится, несрочные продления ждут
        hold = T.HOLD.exists() and T.held()
    except Exception:
        hold = False
    todo = plan()
    best = sorted((t["ca"] or 0 for t in todo), reverse=True)[:11]
    mid = best[len(best) // 2] if best else 0         # середина одиннадцати сильнейших
    try:                                              # 01.02.2011: трое переросших в месяц отказывали, а Тамиру и Мбоме (согласны) не предлагали
        refuse = __import__("outgrown").refusers(gd)
    except Exception as e:
        refuse = set()
        __import__("fmapi").log({"type": "alert", "text": "Кто откажется продлевать — не посчитано", "detail": repr(e)[:150]})
    yes_now, no_now = set(), set()
    try:
        yes_now, no_now = ending(today)
        # 19.03.2013: Черноруков (GK, 148/159, цена $394 тыс.) согласен, а продление «на продажу» ждало последних 60 дней — после летнего окна
        info = __import__("outgrown").rows(gd)
        yes_now |= {n for n, x in info.items() if (x.get("end") or "")[:4] == str(today.year) and x["interest"] >= __import__("willing").MIN_INTEREST} - no_now - refuse
        refuse = (refuse | no_now) - yes_now
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Кто согласен продлить перед концом контракта — не спрошено", "detail": repr(e)[:150]})
    try:                                              # 01.02.2011: Бургос (26, 130) — запас на этот год и дальше вне состава, а продлевать собирались до 2013
        import value_audit as VA
        ahead = VA.future([p for p in R.squad(reserves=True)[1] if p["name"] not in no_now])      # 28.11.2012: Очоа «вне состава через год» — считали с двенадцатью уходящими
    except Exception as e:
        ahead = {}
        __import__("fmapi").log({"type": "alert", "text": "Кто нужен через год — не посчитано", "detail": repr(e)[:150]})
    have = {t["name"] for t in todo}
    if yes_now - have:                                # согласные, но вне плана: Медрано (DC, 22, 130/160, $1 300) — тоже товар
        cons_ = our_contracts()
        todo += [{"name": p["name"], "ptr": p["ptr"], "age": p["age"], "ca": p["ca"], "pa": p["pa"], "contract": cons_[p["name"]], "renew": True,
                  "why": f"кончается в {cons_[p['name']].get('end_year')}, на продажу", "target_end": None}
                 for p in R.squad(reserves=True)[1] if p["name"] in yes_now - have and p["name"] in cons_ and for_sale(p, cons_[p["name"]].get("wage"))]
    for t in sorted(todo, key=lambda t: (not star(t, mid), t["contract"].get("end_year") or 9999)):      # у кого контракт кончается раньше — первым
        prev = sent.get(t["name"])
        # 24.12.2026: стояло ниже проверок «откажется» и «нужен ли через год» — до Мартинеса (ML, 31) правило не доходило никогда
        # 23.12.2026 (пользователь):
        # бессрочный контракт и уже отказался от обычного → на продажу (transfer_list: не купят за 45 дней — отпускаем)
        if t["name"] in open_refusers({t["name"]: t["contract"]}):
            import transfer_list as TL
            import swap_wages as SW
            gd_, pl_ = R.squad(reserves=True)
            if t["name"] in __import__("squad_plan").plan(pl_, gd_)["keep"] or M.u32(t["ptr"] + 0xEC) in SW.regulars():
                continue                              # нужен составу: клубам его предлагает offload
            done_tl = json.load(open(TL.DONE, encoding="utf-8")) if TL.DONE.exists() else {}
            if t["name"] not in done_tl:
                p_ = next((q for q in R.squad(mode="fast", reserves=True)[1] if q["name"] == t["name"]), None)
                r = TL.set_status(p_) if p_ else {"error": "не найден"}
                if r.get("ok"):
                    done_tl[t["name"]] = gd
                    __import__("safe_json").dump(done_tl, TL.DONE)
                fmapi.log({"type": "decision" if r.get("ok") else "alert", "text": f"Контракт без срока: {t['name']} отказался от обычного — выставлен на продажу",
                           "detail": f"отказ {prev['date'] if prev else 'по отметке в контракте'}; не купят за 45 дней — отпускаем по правилу transfer_list; {r}"})
            continue
        if not t["renew"] or len(done) >= max_offers or t["name"] in refuse or only_ending and t["name"] not in yes_now:
            continue
        resell = None
        if ahead.get(t["name"]) and not any(ahead[t["name"]][1:]) and not (t["age"] <= VA.STAR_AGE and (t.get("pa") or 0) >= VA.STAR_PA):
            resell = for_sale(t, t["contract"].get("wage")) if t["name"] in yes_now else None
        if ahead.get(t["name"]) and not any(ahead[t["name"]][1:]) and not (t["age"] <= VA.STAR_AGE and (t.get("pa") or 0) >= VA.STAR_PA) and not resell:
            continue                                  # новый срок — это годы после нынешнего, а в них он вне состава
        early = "пока согласен" in t["why"]           # ждать месячной проверки нельзя: согласие пропадает за недели
        if only_stars and not star(t, mid) and not early and (t["contract"].get("end_year") or 9999) > today.year:
            continue
        # 12.03.2008: бюджет вырос 16.02 ($17,6 → $31,1 тыс.), но Карчаве (19, 157, частичный) полный не предлагали — место держалось под
        # покупки, а его съели 9 новичков на вырост; к 12.03 места нет. Свои будущие звёзды — первыми, держанием не откладываются
        if hold and (t["contract"].get("end_year") or 0) > today.year and not star(t, mid):
            continue
        # 09.10.2007: Браун (33, основной FC, частичный до 30.11.2007) с августа ни разу не продлевался — «нужен полный» пропускался при нехватке
        # места даже с контрактом, кончающимся в этом году. Кончается в этом году — не пропускаем: место под него — его же нынешняя зарплата
        expiring = (t["contract"].get("end_year") or 9999) <= today.year
        if poor and ("нужен полный" in t["why"] or "кончается" in t["why"]) and not expiring and spare_room() < 50 and not star(t, mid):      # остальное место — под новых игроков
            continue
        prev = sent.get(t["name"])
        # 21.12.2026: отказ продлевать («not interested») — следующий заход через 60 дней, а не 30 (Али, Мвамба, Хаке, Сану)
        wait = 60 if prev and (prev.get("result") or {}).get("refused") else 30
        # 14.07.2007: место после Кудаша ушло на полный контракт Сандерсу (до 2011), а Шемену (до 30.11.2007) пропустили — ждали 30 дней ответа
        # на предложение 30.06, которое было ниже формулы. Звезде, у которой контракт кончается в этом году, — повтор через неделю
        if star(t, mid) and (t["contract"].get("end_year") or 9999) <= today.year:
            wait = 7
        if prev and (prev.get("result") or {}).get("later"):
            wait = 7
        if early and (t["contract"].get("end_year") or 0) >= today.year + 3 and prev and prev["date"] >= "2013-04-28":
            wait = 120                                # лишний год к длинному контракту: отказал — не докучаем
        old_cut = (prev or {}).get("result") or {}      # до 19.03.2013 премию урезали или после отказа поднимали не то — спросить заново сразу
        if prev and prev["date"] < "2013-03-20" and (str(old_cut.get("error")).startswith("дорого") or old_cut.get("sent") and "Appearance Fee" in (old_cut.get("clauses") or [])
                                                     and (today - datetime.date.fromisoformat(prev["date"])).days > 10):
            wait = 0
        if today.month == 2 and 10 <= today.day <= 15:  # 14 февраля зарплаты по контрактам растут на 10 %, и за ними запрос: Харрис отказал 15.02.2013
            continue
        if t["name"] in yes_now and (prev or {}).get("result", {}).get("refused"):      # отказал раньше, а сейчас согласен
            wait = min(wait, LAST_EVERY - 1)
        if prev and (today - datetime.date.fromisoformat(prev["date"])).days <= wait:
            continue
        uid = struct.unpack("<i", M.mem(t["ptr"] + 0xEC, 4))[0] if t.get("ptr") else None
        if not uid:
            continue
        # 15.12: срок по возрасту (Свирков, 34 года, получил 3.5 г. — зарплата висела бы после спада)
        age = t["age"] or 30
        yrs = term(age, t.get("pa"), ca=t.get("ca"))                   # 18.12.2026: было 3.5 / 2.5 / 1.5 / 0.5; 11.08.2007: и по потолку
        # 01.02.2007: Шандору (32) «продлили» на 0,5 года — до того же 30 ноября 2007, что и было, с выплатой; а Браун (32, 111) осенью ушёл бы даром.
        # Кончается в этом году, а срок по возрасту — тоже до этого ноября: решаем с августа (видно, играет ли он) и сразу на год дальше
        if yrs < 1 and t["contract"].get("end_year") == today.year and today.month < 12:
            if today.month < 8:
                continue
            if not (seasons(age, t.get("ca"), t.get("pa")) or 0) and seasons(age, t.get("ca"), t.get("pa")) is not None:
                # 22.12.2009: Рохас (34), Синев (36), Пиньеда (33) — в августе 2008 продлены ещё на год, через год сидели лишними: выплаты $48 тыс.
                fmapi.log({"type": "review", "text": f"Не продлеваем: {t['name']} ({age}, уровень {t.get('ca')}) — уйдёт бесплатно в ноябре",
                           "detail": "через год будет слабее нашего 22-го (contracts.seasons)"})
                continue
            yrs = 1.5
        yrs, cap_need = resell or needed_term(t, ahead.get(t["name"]), yrs, gd)
        if early and cap_need is None:                # прибавка за весь срок — не больше нынешней цены игрока
            cap_need = round((t["contract"].get("wage") or 0) + asset_usd(t, gd) / (12 * yrs))
        if cap_need is not None and (t.get("ca") or 0) >= 150 and (w_ := __import__("world").pay_limit(uid)):      # 29.06.2013: своему из десятки мира — сколько просит
            cap_need = max(cap_need, w_)
        old_end = t["contract"].get("end_year") or 0      # 22.12.2009: срок по нужности бывает не длиннее нынешнего — тогда продлевать нечего
        if str(t["why"]).startswith("кончается в") and today.year + int(yrs) + (today.month == 12) <= old_end:
            continue
        # 06.09.2006: совет поднял потолок с $3 982 до $8 147, и за один заход полные контракты получили Брещенко, запасной Кудаш (58, $1 005!) и
        # Сиверчук — третий залез в деньги, отложенные на выкуп Сорочинского (93). Проверяли только «место ещё есть», а не хватит ли его на
        # этот запрос. Теперь предел — нынешняя зарплата плюс свободное сверх резерва; запасному — не больше средней доли фонда на человека
        top = None
        if poor and "нужен полный" in t["why"]:
            now_w = t["contract"].get("wage") or 0
            if star(t, mid):
                import transfers as T
                top = now_w + T.free_room(json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {})
            else:
                top = now_w + spare_room()
            if "замена" in t["why"] and not star(t, mid):      # 14.07.2007: Шемена (вратарь-замена, 20, 147) просил $1 000, а предел запасного $878
                top = min(top, SUB_SHARE * __import__("transfer_list").budget()[1])
            if top <= now_w and not expiring:
                continue
            top = max(top, now_w)
        part = None
        if top is not None and (star(t, mid) or "основа" in t["why"]) and expiring:
            # 10.07.2007: Шемене (20, 98/147) контракт до 30.11.2007, полный стоит ≈$1 105 — места нет; не продлить вовсе — уйдёт даром. Полный не
            # помещается → продлеваем частичный, как просит (полный — когда освободится место)
            import wage_ask as W_
            import wage_rule
            ask = W_.ask(t["ptr"]) if t.get("ptr") else None
            if ask and top < wage_rule.full_time(ask, wage_rule.PLAYER_LINE):
                part = ask
        was = (prev or {}).get("result") or {}
        if was.get("length_was") and ((was.get("length_code") or 0) > was["length_was"] or ((was.get("bonuses") or {}).get("Appearance fee") or 0) == 190):
            NOT_WAGE[str(uid)] = True                 # прошлый отказ — из-за срока или премии за выход (просимую зарплату давали): её не поднимаем
        if part:
            r = offer_full_time(uid, years=yrs, max_wage=max(top, round(part * 1.05)), full=False, renew_end=old_end,
                                why=f"Контракт: {t['name']} ({age}, CA {t['ca']}, PA {t['pa']}) — частичный {yrs} г.: срок кончается, на полный места нет")
        else:
            r = offer_full_time(uid, years=yrs, renew_end=old_end if old_end > 1950 else None, max_wage=min((x for x in (top, cap_need) if x is not None), default=None), why=f"Контракт: {t['name']} ({age}, CA {t['ca']}, PA {t['pa']}) — полный {yrs} г.: {t['why']}", good=any(k in t["why"] for k in ("перспектива", "запасной")))
        if r.get("over_budget"):                          # не записываем: повторить, как только освободится место
            soon = (t["contract"].get("end_year") or 0) <= today.year      # 02.08.2008: Пикадо (частичный до 11.2009) — не тревога, а запись
            fmapi.log({"type": "alert" if soon else "review", "text": f"Продление {t['name']} ждёт: зарплаты выше бюджета совета", "detail": "освободят место уходящие лишние игроки"})
            sent[t["name"]] = {"date": gd, "uid": uid, "result": {"over_budget": True, "want": r.get("want")}}      # 03.2009: 40 открытий экрана контракта за 3 ч ради одних и тех же — повтор через 30 дней
            if poor:                                  # этот не помещается — следующий может поместиться
                continue
            break
        sent[t["name"]] = {"date": gd, "uid": uid, "result": {k: v for k, v in r.items() if k != "top"}}
        done.append(t["name"])
    __import__("safe_json").dump(sent, SENT)
    return done



def raise_unhappy(max_offers=2):
    """15.12 (Малый, 31.08: средняя 8.0, мораль 7/20, «Feels he should get a pay-rise…»): недоволен зарплатой (data/concerns.json),
    играет (≥3 из последних 5 матчей) и CA выше медианы → новый контракт по его запросу, не выше лимита совета
    (проверяет offer_full_time). Не чаще раза в 60 дней на игрока."""
    import datetime
    import player_talk
    gd, pl = R.squad(mode="fast")
    today = datetime.date.fromisoformat(gd)
    conc = json.load(open(DATA / "concerns.json", encoding="utf-8"))["players"]
    wants = {c["name"] for c in conc if any(x["kind"] == "контракт" for x in c.get("concerns", []))}
    import squad_plan
    wants &= set(squad_plan.plan(R.squad(reserves=True)[1], gd)["keep"])          # 16.12: лишним ни продлений, ни прибавок
    med = sorted(p.get("ca") or 0 for p in pl)[len(pl) // 2]
    form, sent, done = player_talk.form(), _sent(), []
    try:
        cons = our_contracts()
    except Exception:
        cons = {}
    for p in pl:
        n, age = p["name"], p.get("age") or 30
        prev = sent.get(n + " / прибавка")
        # 21.12.2026 (мораль основы 2015: Кола — получает $12 015 при запросе ~$23 100, прибавки не было ни разу): условие «≥3 из
        # последних 5 матчей» отсекало тех, кто не играл не по своей вине (дисквалификация, травма, сборная), хотя он в основе.
        # Важно место в составе по силе (как обещание роли): ключевой или основной — да; ротация — по-прежнему по игре
        uid0 = struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0]
        plays = form.get(n, (0, 0, 0))[1] >= 3 or _honest_role(uid0) in ("Key Player", "First Team")
        if n not in wants or (p.get("ca") or 0) <= med or not plays or len(done) >= max_offers:
            continue
        if __import__("transfer_list").by_request(p):     # 16.02.2013: выставлен по своей просьбе — контракт не обсуждает
            continue
        gap = 60
        try:                                           # 20.12.2026: Михо и Мвапе (контракты до 30.11.2013) отказались 22.05 — за 6 мес. до конца
            end = cons.get(n, {}).get("end")           # 60 дней — это две попытки; при конце в пределах 9 мес. пробуем раз в 14 дней
            if end and (datetime.date.fromisoformat(end) - today).days <= 270:
                gap = 14
        except Exception:
            pass
        # 21.12.2026: Али, Мвамба, Хаке, Сану, Мвапе — окно продления открывали до 13 раз за полгода, каждый раз «not interested».
        # После двух отказов подряд — снова раз в 60 дней
        if prev and (prev.get("refusals") or 0) >= 2:
            gap = 60
        if prev and (today - datetime.date.fromisoformat(prev["date"])).days < gap:
            continue
        uid = struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0]
        yrs = term(age, p.get("pa"), ca=p.get("ca"))                   # 18.12.2026: было 3.5 / 2.5 / 1.5 / 0.5
        r = offer_full_time(uid, years=yrs, why=f"Прибавка: {n} ({age}, CA {p['ca']}, средняя {form.get(n, ('—',))[0]}) — недоволен зарплатой")      # 21.12.2026: без матчей (дисквалификация) формы нет — KeyError
        sent[n + " / прибавка"] = {"date": gd, "uid": uid, "result": {k: v for k, v in r.items() if k != "top"},
                                   "refusals": ((prev or {}).get("refusals") or 0) + 1 if r.get("refused") else 0}
        __import__("safe_json").dump(sent, SENT)
        if r.get("refused"):                              # не поломка: игрок сейчас не продлевает — пробуем снова через 60 дней (sent)
            fmapi.log({"type": "review", "text": f"Прибавка: {n} пока не хочет продлевать контракт", "detail": "агент: «not currently interested in renewing»; повтор через 14–60 дней"})
        elif r.get("later"):                              # «будущее в клубе неясно»: за него торгуются — запись уже есть
            pass
        elif r.get("error"):
            # 19.12.2026: Црган (05.09.2011), Мвапе (15.04.2012) — «просит None»: запрос не прочитан; в тревогу — верх окна, чтобы
            # увидеть, что игра пишет вместо суммы
            fmapi.log({"type": "alert", "text": f"Прибавка не предложена: {n}", "detail": f"{r['error']}; просит {r.get('want')}, лимит {r.get('limit')}; окно: {(r.get('top') or '')[:300]}"})
        else:
            done.append(n)
    return done


SQUAD_KEEP = 22    # 11 + 7 запасных + 4 ротации


FRESH_DAYS = 90


def newcomers(gd):
    """Имена подписанных не раньше FRESH_DAYS дней назад — их не продаём. 06.01.2009: смотрели signing_tried.json старого набора (в этой
    карьере файла нет вовсе), и Забару (подписан 30.12) предложили клубам через 5 дней. Свободные — willing_sent, купленные — transfers_sent."""
    import datetime
    today, out = datetime.date.fromisoformat(gd), set()
    for f in ("willing_sent.json", "transfers_sent.json"):
        try:
            rows = json.load(open(DATA / f, encoding="utf-8")).values()
        except (OSError, ValueError):
            continue
        out |= {v["name"] for v in rows if v.get("sent") and v.get("date") and v.get("name") and 0 <= (today - datetime.date.fromisoformat(v["date"])).days <= FRESH_DAYS}
    return out


def open_refusers(cons):
    """Контракт без срока, а обычный подписывать не хочет (окно отказало или отметка NO_RENEW). Правило пользователя 23.12.2026.
    Лишний — на трансфер (auto). Нужный составу — только в окно и не дешевле price.floor: «Transfer listed» роняет мораль на
    4–6 пунктов, а recall снимал бы его как нужного, и так по кругу (Мартинес, 25.01.2014). → {имя}"""
    sent = _sent()
    return {n for n, c in cons.items() if c.get("open_end") and (c.get("no_renew") or ((sent.get(n) or {}).get("result") or {}).get("refused"))}


def payroll_plan():
    """15.12 (пользователь).
    Правило без ИИ: CA ≤ медианы основы, возраст ≥ 21 (молодых с запасом роста не трогаем: PA − CA ≥ 30), не нужен для
    глубины (в основе больше SQUAD_KEEP) → разгрузка (сначала самые дорогие по з/п на единицу CA). → data/payroll.json."""
    gd, pl = R.squad(reserves=True)
    pl = [p for p in pl if p["team"] == 0 or (p.get("ca") or 0) >= 45]             # юниоры дубля — не в счёт
    cons = our_contracts()
    cas = sorted(p.get("ca") or 0 for p in pl)
    med = cas[len(cas) // 2]
    rows = []
    for p in pl:
        c = cons.get(p["name"]) or {}
        rows.append({"name": p["name"], "age": p.get("age"), "ca": p.get("ca"), "pa": p.get("pa"),
                     "wage": c.get("wage"), "end_year": c.get("end_year"), "kind": c.get("kind"),
                     "above_median": (p.get("ca") or 0) > med})
    fresh = newcomers(gd)                           # только что подписанных (≤ 90 дней) не разгружаем
    import player_talk                              # кто сыграл ≥2 из последних 5 матчей — не выставляем
    import transfer_list as TL_
    selling = TL_.surplus(pl, gd)
    playing = {n for n, (_, g, _) in player_talk.form().items() if g >= 2} - (selling if TL_.winter(gd) else set())      # зимой матчей нет
    import squad_plan                               # 23.09: состав 20 человек — остальных продаём
    sp = squad_plan.plan(pl, gd)
    good = sp["keep"]
    cand = [r for r in rows if r["name"] in sp["extra"] and r["name"] not in fresh and r["kind"] != "LOAN_CONTRACT"
            and r["name"] not in playing                         # 27.08: Богуш и Муравейников (средняя 8.0) были в плане
            and r["name"] not in __import__("transfer_list").talents(pl, gd)]      # 18.12.2026: Харитонова (22, 108/151) предлагали клубам
    # 05.01.2010: сначала те, чья продажа даёт больше денег: оценка игры + зарплаты до конца контракта
    val = {p["name"]: struct.unpack("<i", M.mem(p["ptr"] + 0x24, 4))[0] * 1.9 for p in pl}
    gain = lambda r: (val.get(r["name"]) or 0) + (r["wage"] or 0) * 12 * max(0, (r["end_year"] or 0) - int(gd[:4]))
    cand.sort(key=lambda r: (r["name"] not in selling, -gain(r)))
    excess = len(cand)
    out = {"date": gd, "median_ca": med, "squad": len(pl), "keep": SQUAD_KEEP,
           "offload": cand[:excess], "offload_candidates": cand, "renew_only_above": med, "rows": rows}
    __import__("safe_json").dump(out, DATA / "payroll.json")
    return out


OWN_WAIT = (2, 10)            # до этого дня зимой ждём ставку клуба, что может дать больше цены председателя; с марта покупателей почти нет
PER_VISIT, OFFER_GAP = 3, 2   # клубам за один раз и дней между разами
LOAN_WAIT = 10               # 28.07.2011: было 45 дней — Бургос и Потапов, предложенные в аренду в июле, до конца окна не продавались
DELAY = 0.3                  # не продали сейчас — продадим зимой: теряем такую долю цены и полгода зарплаты


def sale_loss(tag, wage, free, value):
    """Что теряем, если игрока не предложить в это окно: уходящий даром — всю цену, остальные — DELAY цены и полгода зарплаты.
    28.07.2011: очередь шла по цене и зарплате до конца контракта, и Ортис с Сандерсом (уйдут в ноябре даром) стояли последними;
    до конца окна мест в очереди семь — по одному игроку в пять дней."""
    return (value if free else DELAY * tag + 6 * (wage or 0))


# 14.08.2011 (data/probe/offer_reply.py): из 89 предложений ответили на 12, девять раз — в первые 5 дней → ждать дольше незачем:
# через HIGH_DAYS — по ценнику, дальше повтор по той же цене каждые AGAIN дней (было раз в 30 — одна попытка за окно)
AGAIN = 8
HIGH, HIGH_DAYS = 1.4, 6     # 17.07.2011: Джурински ($350 тыс.) и Иванов ($220 тыс.) ушли ровно по запросу за 5 дней — просили мало.
                              # Сначала предлагаем за 1,4 ценника; за столько дней не купили — второй раз за сам ценник


LAST_AGAIN = 8               # кто через год уйдёт даром, того предлагаем снова через столько дней (остальных — через 30)
# 27.03.2012, наши предложения клубам и продажи с 2009 года: март–апрель 32 → 0, январь–февраль 64 → 6, июль–август 39 → 13 ($3,7 млн).
# С марта до 20 июня покупателей почти нет → предлагаем раз в QUIET_DAYS, время тратим летом. Ставки, что приходят сами, это не трогает
QUIET_DAYS = 30


def quiet(day):
    return (3, 1) <= (day.month, day.day) <= (6, 20)




LAST_STEP = 0.85              # уходящего даром: каждый следующий раз просим на 15 % меньше, до рыночного ценника


def last_ask(worth, tag, asked, offered, today):
    """01.01.2013: Премрла (контракт до ноября, продлевать не станет) предлагали по оценке игры $1,342 млн — столько мы сами за него отдали, — а по ценнику
    он стоит $517 тыс.: никто не купит, и осенью уйдёт даром. Ниже рынка не опускаемся. asked — [дата, доля оценки], offered — дата прошлого
    предложения. → доля оценки, которую просим сейчас"""
    import datetime
    near = lambda d: bool(d) and 0 <= (today - datetime.date.fromisoformat(d[:10])).days <= 60
    was = asked[1] if asked and near(asked[0]) else 1.0 if near(offered) else None
    return 1.0 if was is None or not worth or not tag else max(min(1.0, tag / worth), min(1.0, was) * LAST_STEP)


def _clubs_price(usd):
    """Цена в открытом окне «Offer To Clubs» (обработчик тот же 0x587A30, событие chch, свойство valu в £). → что показал экран, $, или None."""
    import re
    import transfer_offer as T
    name, o = U.screen_root()
    if name != "OFFER_TO_CLUBS_SCREEN":
        return None
    M.get("/call", fn=hex(T.HANDLER), this=hex(o), args=f"{int.from_bytes(b'chch', 'big'):#x},{U.make_pvl({'valu': round(usd / T.GBP_TO_USD)}):#x}")
    for _ in range(8):                                # окно перерисовывается 0,5–1,5 с, и текста в это время нет
        time.sleep(0.5)
        m = re.search(r"value of transfer is \$([\d,.]+)([KM]?)", " ".join(x[3] for x in U.screen_texts()))
        got = round(float(m[1].rstrip(".").replace(",", "")) * {"": 1, "K": 1e3, "M": 1e6}[m[2]]) if m else None
        if got and abs(got - usd) <= 0.1 * usd:
            return got
    return None


WANTED_UP = 1.25
WANTED_DAYS = 75             # ставки за столько последних дней — спрос ещё жив


def wanted(pl, gd, cons):
    """{имя: $} — невыставленные, за кого клубы уже давали не меньше нашего минимума (price.floor): предлагаем сами за лучшую из ставок.
    20.08.2011: за Фири (149/177, оценка $285 тыс.) ЦСКА и киевское «Динамо» четыре раза давали $859 тыс., ставки отвергла игра (указание 4),
    а клубам его не предлагали; минимум с учётом замены (Хассан) — $701 тыс."""
    import offers as O
    import price as P
    keep = {}
    try:
        keep = json.load(open(DATA / "keep_players.json", encoding="utf-8"))
    except (OSError, ValueError):
        pass
    best, out = {}, {}
    for x in O.letters(days=WANTED_DAYS):
        best[x["player"]] = max(best.get(x["player"], 0), x["usd"])
    for p in pl:
        n, usd = p["name"], best.get(p["name"], 0)
        c = cons.get(n) or {}
        if not usd or c.get("kind") == "LOAN_CONTRACT" or (keep.get(n) or {}).get("until", "") >= gd or p.get("injured"):
            continue
        value = struct.unpack("<i", M.mem(p["ptr"] + 0x24, 4))[0] * 1.9
        if usd >= P.floor(p, O.verdict_of(n)[0], value):
            out[n] = usd
    # 24.08.2011: Фири и Тамир — по одному замена есть, а вместе защита могла просесть → следующего предлагаем, если его цена
    # покрывает потерю силы уже без предыдущих (и без тех, кто всё равно уходит)
    import outgrown as G
    adult = [p for p in pl if (p.get("age") or 0) >= R.MIN_AGE]
    gone, ok = set(G.last_chance(gd)), {}
    for n in sorted(out, key=lambda n: -out[n]):
        lost = max(G._loss(adult, gone - {n}, y, {n}).get(n, 9) for y in (0, 1))
        if out[n] >= G.MARGIN * lost * G._point_usd():
            ok[n] = out[n]
            gone.add(n)
        else:
            fmapi.log({"type": "review", "text": f"Клубам не предлагаем {n}: без него и уже предложенных состав слабее на {lost:.1f}",
                       "detail": f"давали ${out[n]:,}, потеря стоит ${G.MARGIN * lost * G._point_usd():,.0f}; вместе уходят {', '.join(sorted(gone)) or 'никто'}"})
    return ok


EARLY_VISIT, DROP_DAYS, REPLY_DAYS = 12, 45, 7      # до закрытого окна — всех сразу: заходов в эти две недели один-два


def before_drop(gd, today):
    """Кого предлагать и при закрытом окне: уходят даром, продать выгодно (outgrown.to_sell). Предложение игра рассылает
    всем клубам мира (надпись окна «faxed to the managers of every club»), желающего клуба в списке целей не требуем.
    21.05.2013: у десяти контракт до 30 ноября; за полгода до конца, 31 мая, оценка падает до 0,55, а ждали бы 1 июля. Предлагаем в последние
    DROP_DAYS дней перед падением и с 21 июня (июнь: клубы уже торговались за Иванова и Джурински). Уйдут, когда окно откроется. → {имя}"""
    import outgrown as G
    try:
        half = {n for n, x in G.rows(gd).items() if x.get("end") and
                REPLY_DAYS <= (datetime_date(x["end"]) - today).days - G.HALF_YEAR <= DROP_DAYS}      # 19.06.2013: за 183 дня клубы ждут его даром (engine/fax.py); 26.05 предложили за 5 дней до этого — ответить не успели
        june = (6, 21) <= (today.month, today.day) <= (6, 30)
        if not half and not june:
            return set()
        soon = G.last_chance(gd)
        sq = R.squad(reserves=True)[1]
        sell = {n for n, _, _ in G.to_sell(sq, gd)}
        late = {n for n, o in _fax(sq, sell, gd).items() if o} if june else set()      # контракт дольше, и клубы, готовые платить, есть
        return {n for n in sell if n in soon and n in half} | late
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Кого предложить до окна — не посчитано", "detail": repr(e)[:150]})
        return set()


FAX_AGAIN = 60               # дней: по цене клубов просим один раз, без ответа — дальше по обычной


def _fax(pl, names, gd):
    """Кто из клубов ответит на предложение и сколько даст (engine/fax.py). → {имя: [[$, клуб], …]}; не посчиталось — {}"""
    try:
        cons = our_contracts()
        who = [p for p in pl if p["name"] in names and (cons.get(p["name"]) or {}).get("end")]
        return __import__("fax").answers(who, {p["name"]: str(cons[p["name"]]["end"]) for p in who}, gd) if who else {}
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Кто из клубов ответит на предложение — не посчитано", "detail": repr(e)[:150]})
        return {}


def datetime_date(s):
    import datetime
    return datetime.date.fromisoformat(str(s)[:10])


def offload(max_players=3):
    """Разгрузка по payroll_plan: профиль игрока → боковое меню «Offer To Clubs » (MODAL_MENU, событие itsl, id 3;
    найдено 15.12 на Любчуке: тихо, ответ клубов — позже во входящих). «Release On A Free» (id 5) НЕ используем —
    выплата остатка контракта. Отправленные — data/offload_sent.json (повтор не чаще раза в 30 дней)."""
    import datetime
    plan = payroll_plan()
    gd = plan["date"]
    path = DATA / "offload_sent.json"
    sent = json.load(open(path, encoding="utf-8")) if path.exists() else {}
    today = datetime.date.fromisoformat(gd)
    _, pl = R.squad(mode="fast", reserves=True)
    ptr = {p["name"]: p["ptr"] for p in pl}
    done = []
    try:
        __import__("price_matrix").save_tags(pl, gd)
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Ценники для пульта не записаны", "detail": repr(e)[:150]})
    # 01.09 (подсказка игры): «If you offer too many of your players … in a short space of time, you may damage your team's
    # morale» — не больше одного предложения за 14 дней (27.08–01.09 ушло четыре)
    # 06.08.2011 (data/probe/morale_offers.py, 253 предложения, 617 снимков морали): после них мораль команды +0,15 против −0,13 в обычные дни,
    # и при пяти и больше за 14 дней — 0,02 → ждать пять дней незачем: по PER_VISIT за раз, не чаще OFFER_GAP дней
    if any((today - datetime.date.fromisoformat(v)).days < OFFER_GAP for v in sent.values() if not v.endswith(("NO", "NOY"))):      # 03.03.2007: состав 38, окно до конца марта → раз в неделю
        return done
    early = None                                     # закрытое окно: предлагаем только этих
    if not __import__("search_window").market_open(today):           # окно закрылось 30.08.2006 («Transfer deadline today»): клубы не покупают,
        early = before_drop(gd, today)               # а мораль от предложений падает (Воронов, 15.09)
        if not early:
            return done
    max_players = EARLY_VISIT if early else PER_VISIT
    # 02.02.2011 (пользователь): Иванова предложили клубам — на другой день две ставки, 1,3 и 1,7 оценки игры. А Кумаре
    # ($144 тыс.), Диаките, Симеонов и Медрано стояли на трансфере с декабря, и клубам их не предлагали ни разу: их держало правило талантов
    # payroll_plan. Теперь предлагаем всех, кто выставлен, — начиная с тех, за кого больше дадут
    cons, have, more = our_contracts(), {r["name"] for r in plan["offload"]}, []
    try:
        going = set(__import__("transfer_list").outgrown(R.squad(mode="fast", reserves=True)[1], gd))
    except Exception as e:
        going = set()
        fmapi.log({"type": "alert", "text": "Кого предложить клубам — переросших не посчитали", "detail": repr(e)[:150]})
    squad = R.squad(mode="fast", reserves=True)[1]
    worth = {p["name"]: struct.unpack("<i", M.mem(p["ptr"] + 0x24, 4))[0] * 1.9 for p in squad}
    import outgrown as G
    was = G.last_year(gd)
    # 20.03.2011: Сандерс (оценка $279 тыс., контракт до ноября) предложен 17.03 по полной оценке, повтор был бы через 30 дней — окно закрыто.
    # К июлю до конца контракта останется меньше полугода, и оценка упадёт почти вдвое → за две недели до конца окна — со скидкой offers.FAIR
    try:
        last = G.last_chance(gd)                     # 28.07.2011: было «и среди переросших» — Ортис и Сандерс шли по цене с долгим контрактом
    except Exception as e:
        last = set()
        fmapi.log({"type": "alert", "text": "Кто уйдёт даром — не посчитано", "detail": repr(e)[:150]})
    no_term = open_refusers(cons)
    going |= no_term
    cheap = not __import__("search_window").market_open(today + datetime.timedelta(days=14))
    kp = DATA / "offload_ask.json"                   # {имя: [дата, во сколько ценников просили]}
    sent_k = json.load(open(kp, encoding="utf-8")) if kp.exists() else {}
    raw = {p["name"]: __import__("price_matrix").tag(p, gd) or 0 for p in squad}
    tags = {n: max(worth[n], raw[n]) for n in raw}
    for p in squad:                                  # просим не меньше, чем согласимся взять: ставку по запросу отклонил бы offers
        if p["name"] in no_term:
            try:
                import offers as O_
                tags[p["name"]] = max(tags[p["name"]], __import__("price").floor(p, O_.verdict_of(p["name"])[0], worth[p["name"]]) or 0)
            except Exception as e:
                fmapi.log({"type": "alert", "text": f"Минимум за {p['name']} не посчитан", "detail": repr(e)[:150]})
    for p in squad:
        c = cons.get(p["name"]) or {}
        fc = M.u32(M.u32(p["ptr"] + 0x16C)) if M.u32(p["ptr"] + 0x16C) else 0
        if p["name"] not in have and c.get("kind") != "LOAN_CONTRACT" and (p["name"] in going or fc and M.mem(fc + 0x27, 1)[0] & 1):
            if p["name"] not in going and G.worth_wait(p, worth[p["name"]], c.get("wage"), c.get("end"), gd, was.get(p["name"])):
                continue
            more.append({"name": p["name"], "age": p.get("age"), "ca": p.get("ca"), "wage": c.get("wage"), "end_year": c.get("end_year")})
    try:
        want_p = wanted(squad, gd, cons)
    except Exception as e:
        want_p = {}
        fmapi.log({"type": "alert", "text": "За кого уже давали хорошую цену — не посчитано", "detail": repr(e)[:150]})
    names = have | {r["name"] for r in more}
    more += [{"name": p["name"], "age": p.get("age"), "ca": p.get("ca"), "wage": (cons.get(p["name"]) or {}).get("wage"),
              "end_year": (cons.get(p["name"]) or {}).get("end_year")} for p in squad if p["name"] in want_p and p["name"] not in names]
    plan["offload"] = sorted(plan["offload"] + more, key=lambda r: -((worth.get(r["name"]) or 0) + (r["wage"] or 0) * 12 * max(0, (r["end_year"] or 0) - int(gd[:4]))))
    plan["offload"].sort(key=lambda r: -sale_loss(tags.get(r["name"]) or 0, r["wage"], r["name"] in last, worth.get(r["name"]) or 0))
    if early:
        plan["offload"] = [r for r in plan["offload"] if r["name"] in early]
    fax = _fax(squad, {r["name"] for r in plan["offload"]}, gd)
    fp = DATA / "fax_sent.json"                      # {имя: [дата, $]} — когда просили цену, посчитанную по клубам
    fax_sent = json.load(open(fp, encoding="utf-8")) if fp.exists() else {}
    lp = DATA / "loan_offers.json"
    loans = json.load(open(lp, encoding="utf-8")) if lp.exists() else {}
    ap = DATA / "asked_about.json"                   # 24.12.2007: «Лида» дважды спрашивала цену Бычковского → сначала те, кем уже интересуются
    asked = json.load(open(ap, encoding="utf-8")) if ap.exists() else {}
    # 28.07.2013: с 31 мая 25 предложений из 31 — такие игроки (Атуи, Премрл, Бака и Мартинес по 4 раза), ответов 0 (с 2009 года 0 из 85), а мест
    # за раз только PER_VISIT. Кого клуб уже держит в целях (_club_cap) — предлагаем
    ends = {r["name"]: (cons.get(r["name"]) or {}).get("end") for r in plan["offload"]}
    free = {n for n, e in ends.items() if e and 0 <= (datetime_date(e) - today).days <= __import__("fax").FREE and not _club_cap(n, gd)}
    if free:
        fmapi.log({"type": "review", "text": f"Клубам не предлагаем: {len(free)} — контракт кончается, их ждут даром", "detail": ", ".join(sorted(free))})
    hot = lambda n: n in asked and 0 <= (today - datetime.date.fromisoformat(asked[n])).days <= 120
    for r in sorted(plan["offload"], key=lambda r: (r["name"] not in want_p, not hot(r["name"]))):
        if len(done) >= max_players:
            break
        ln = loans.get(r["name"])                        # 21.07.2007: предложен в аренду — сразу второй раз клубам не шлём. 28.10.2007: но и не навсегда:
        if ln and (today - datetime.date.fromisoformat(ln["date"])).days < LOAN_WAIT:      # Корчагина, Бычковского, Беспанского, Борисика из-за этого больше не продавали
            continue
        if r["name"] in free:                            # до конца контракта полгода: клубы ждут его даром и не отвечают (engine/fax.py)
            continue
        prev = sent.get(r["name"])
        if prev and prev.endswith("NOY"):                # 20.12.2026: юниор без пункта «Offer To Clubs» — каждый месяц открывали зря (×3 за 3 ч)
            if 0 <= (today - datetime.date.fromisoformat(prev[:10])).days < 180:
                continue
            prev = None
        if prev and prev.endswith("NO"):
            if prev[:7] == gd[:7]:
                continue                                 # в этом месяце уже смотрели: пункта нет
            prev = None
        if prev and (today - datetime.date.fromisoformat(prev)).days < (QUIET_DAYS if quiet(today) else LAST_AGAIN if r["name"] in last else HIGH_DAYS if sent_k.get(r["name"]) == [prev, HIGH] else AGAIN):
            continue
        # 25.01.2014: Мусави (152/175, контракт до ноября) предложили 1 января за $3,41 млн, а председатель сам отдал его «Атлетико» за ≈$2,2 млн
        # (price.board_ask), хотя «Динамо» Киев могло дать до $5,36 млн. Уходящего даром зимой тоже сначала ждём — до OWN_WAIT; цена до мая не падает
        if (r["name"] not in last or (today.month, today.day) < OWN_WAIT) and not cheap and not early:      # до конца окна больше двух недель
            try:
                b = __import__("price").own_bid(next(p for p in squad if p["name"] == r["name"]))
            except Exception as e:
                b = None
                fmapi.log({"type": "alert", "text": f"Цена председателя не посчитана: {r['name']}", "detail": repr(e)[:150]})
            if b:
                fmapi.log({"type": "review", "text": f"Клубам пока не предлагаем: {r['name']} — ждём ставки {b[0]}",
                           "detail": f"сам может дать до ${b[1]:,}, а после «Offer To Clubs» председатель отдаст с ${b[2]:,}; " + ("с 10 февраля" if r["name"] in last else "за две недели до конца окна") + " предложим всем"})
                continue
        uid = struct.unpack("<i", M.mem(ptr[r["name"]] + 0xEC, 4))[0]
        U.open_person(uid)
        U.wait(lambda: U.modal_menu_of("Offer To Clubs "), 3)
        # 15.12: choose_modal на профиле молча не работал — до 27.08.2006 никого реально не предлагали
        try:
            if not U.person_action("Offer To Clubs ", why=f"Разгрузка зарплат: {r['name']} ({r['age']}, CA {r['ca']}; " + (
                    "уйдёт даром, продлевать не станет" if r["name"] in last else "клубы уже давали хорошую цену" if r["name"] in want_p
                    else f"≤ медианы {plan['median_ca']}" if (r["ca"] or 0) <= plan["median_ca"] else "лишний") + ") — Offer To Clubs"):
                sent[r["name"]] = gd[:8] + "NO"          # 20.12.2026: без записи те же профили открывались по 7–12 раз за 3 часа
                continue
        except LookupError:                             # у юниоров на молодёжном контракте пункта нет совсем — не открываем их снова (по 4 с)
            sent[r["name"]] = gd + "NOY"                 # на полгода
            # 21.02.2007: пункта нет у первого в списке — работа обрывалась, остальных не предлагали
            fmapi.log({"type": "system", "text": f"Предложить клубам нельзя: {r['name']}", "detail": "пункта нет в меню профиля — следующий"})
            continue
        U.wait(lambda: U.screen_root()[0] == "OFFER_TO_CLUBS_SCREEN", 4)      # 12.02.2012: было всегда 2 с
        time.sleep(0.4)
        asked_usd = None
        fit = _club_cap(r["name"], gd) if r["name"] in last else None
        by_clubs = __import__("fax").price(fax.get(r["name"]) or [])
        old = fax_sent.get(r["name"])
        if by_clubs and by_clubs > max(tags.get(r["name"]) or 0, worth.get(r["name"]) or 0, want_p.get(r["name"]) or 0) \
                and not (old and (today - datetime.date.fromisoformat(old[0])).days <= FAX_AGAIN):
            # 19.06.2013: Силла — оценка игры $329 тыс., а у «Фенербахче», «Лилля» и «Гамбурга» предел и бюджет $4,9–5,5 млн
            seen = _clubs_price(by_clubs)
            fmapi.log({"type": "decision" if seen else "alert", "text": f"Предлагаем клубам {r['name']} за ${by_clubs:,}",
                       "detail": "столько готовы дать: " + ", ".join(f"{k} ${v:,}" for v, k in fax[r["name"]][:3]) + f"; оценка игры ${worth.get(r['name']) or 0:,.0f}; на экране {seen}"})
            asked_usd = by_clubs if seen else None
            fax_sent[r["name"]] = [gd, by_clubs]
            __import__("safe_json").dump(fax_sent, fp)
        elif fit:                                          # уходит даром, а желающий клуб есть: просим не больше его предела
            k0 = last_ask(worth[r["name"]], raw[r["name"]], sent_k.get(r["name"]), prev, today) if raw.get(r["name"]) and worth.get(r["name"], 0) > raw[r["name"]] else 1.0
            want = round(min(fit["cap"], k0 * (worth.get(r["name"]) or fit["cap"])))
            seen = _clubs_price(want)
            fmapi.log({"type": "decision" if seen else "alert", "text": f"Предлагаем клубам {r['name']} за ${want:,}",
                       "detail": f"уйдёт даром; его хочет {fit['name']}, предел ${fit['cap']:,}, отложено ${fit['purse']:,}; оценка игры ${worth.get(r['name']) or 0:,.0f}; на экране {seen}"})
            asked_usd = want if seen else None
            sent_k[r["name"]] = [gd, min(k0, want / max(1, worth.get(r["name"]) or want))]
            __import__("safe_json").dump(sent_k, kp)
        elif r["name"] in want_p:
            # 25.08.2011: за Фири ($859 тыс.) и Тамира ($559 тыс.) в тот же день пришло по две ставки ровно по запросу — просили мало →
            # в начале окна сперва WANTED_UP, через AGAIN дней — столько, сколько давали
            before = asked_k and (today - datetime.date.fromisoformat(asked_k[0])).days <= 60 if (asked_k := sent_k.get(r["name"])) else False
            up = 1.0 if cheap or before else WANTED_UP
            want = round(up * max(want_p[r["name"]], tags.get(r["name"]) or 0))
            sent_k[r["name"]] = [gd, up]
            __import__("safe_json").dump(sent_k, kp)
            seen = _clubs_price(want)
            fmapi.log({"type": "decision" if seen else "alert", "text": f"Предлагаем клубам {r['name']} за ${want:,}",
                       "detail": f"столько за него уже давали; оценка игры ${worth[r['name']]:,.0f}; на экране {seen}"})
            asked_usd = want if seen else None
        elif r["name"] in last and raw.get(r["name"]) and worth.get(r["name"], 0) > raw[r["name"]] \
                and (k := last_ask(worth[r["name"]], raw[r["name"]], sent_k.get(r["name"]), prev, today)) < 1:
            want = round(k * worth[r["name"]])
            seen = _clubs_price(want)
            fmapi.log({"type": "decision" if seen else "alert", "text": f"Предлагаем клубам {r['name']} за ${want:,}",
                       "detail": f"уйдёт даром в этом году; оценка игры ${worth[r['name']]:,.0f}, рынок ${raw[r['name']]:,.0f}, просим {k:.0%} оценки; на экране {seen}"})
            asked_usd = want if seen else None
            sent_k[r["name"]] = [gd, k]
            __import__("safe_json").dump(sent_k, kp)
        elif cheap and r["name"] in last and worth.get(r["name"]):
            import offers as O
            want = round(O.FAIR * worth[r["name"]])
            seen = _clubs_price(want)
            fmapi.log({"type": "decision" if seen else "alert", "text": f"Предлагаем клубам дешевле: {r['name']}", "detail": f"оценка ${worth[r['name']]:,.0f}, просим ${want:,}, на экране "
                       f"{seen}; контракт кончается в этом году, продлевать не станет, окно закрывается"})
        elif tags.get(r["name"]) and r["name"] not in last:
            # в этом окне уже просили HIGH — назад не поднимаем
            asked_k = sent_k.get(r["name"])
            k = 1.0 if cheap or asked_k and (today - datetime.date.fromisoformat(asked_k[0])).days <= 60 else HIGH
            want = round(k * tags[r["name"]])
            seen = _clubs_price(want)
            fmapi.log({"type": "decision" if seen else "alert", "text": f"Предлагаем клубам {r['name']} за ${want:,}",
                       "detail": f"оценка игры ${worth[r['name']]:,.0f}, ценник ${tags[r['name']]:,.0f}, просим ×{k}; на экране {seen}"})
            asked_usd = want if seen else None
            sent_k[r["name"]] = [gd, k]
            __import__("safe_json").dump(sent_k, kp)
        if not U.confirm_screen("OFFER_TO_CLUBS_SCREEN", "Make Proposal"):
            sent[r["name"]] = gd[:8] + "NO"              # 20.12.2026: см. выше — не открывать снова в этом месяце
            continue
        U.wait(lambda: U.screen_root()[0] == "TRANSFER_REASON_DIALOG", 8)      # «Offer <игрок> to club(s)?» — Yes; без окна отправки не было
        time.sleep(0.3)
        yes = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Yes"]
        if U.screen_root()[0] != "TRANSFER_REASON_DIALOG" or len(yes) != 1:
            fmapi.log({"type": "alert", "text": f"Предложение клубам не подтверждено: {r['name']}", "detail": U.screen_root()[0]})
            break
        U.press_addr(yes[0]["addr"], f"Предложить клубам: {r['name']} — Yes")
        if asked_usd:                                    # offers.decide: столько мы сами просили — за эти деньги отдаём
            cp = DATA / "clubs_price.json"
            book = json.load(open(cp, encoding="utf-8")) if cp.exists() else {}
            book[r["name"]] = [gd, asked_usd]
            __import__("safe_json").dump(book, cp)
        U.wait(lambda: U.screen_root()[0] != "TRANSFER_REASON_DIALOG", 5)      # было 3 с; окно закрылось — предложение ушло
        time.sleep(0.5)
        sent[r["name"]] = gd
        done.append(r["name"])
    __import__("safe_json").dump(sent, path)
    return done
