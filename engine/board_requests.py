"""Запросы совету об улучшении баз (пользователь 15.12). Расчёт без ИИ и без экрана.

  python board_requests.py    — уровень баз, согласится ли совет сейчас и чего не хватает → data/facilities.json
  python board_requests.py ask стадион|основная|молодёжная  — попросить совет; согласен → стройка начинается сразу
  python board_requests.py start  — если совет уже согласился, начать стройку сегодня, а не в конце сезона

Как строит игра (исправлено 23.09): согласие совета — только пометка в CLUB_FINANCE (+0xD9 основная, +0xDA молодёжная, +0xD8 стадион);
раз в год 0x765DD0(0x1629230, клуб) исполняет её: база +2 уровня за 90–180 дней, бесплатно; стадион — по деньгам.
Правило игры (0x410E40 — основная база CLUB+0xEB, 0x4113B0 — молодёжная CLUB+0xE1, шкала 1..20; баланс = CLUB_FINANCE+4):
1) баланс < порога по уровню → отказ «нет денег»; 2) высокая репутация при низком уровне → согласие; 3) богатый клуб с базой
< 6 → согласие; 4) иначе случай: random(20) ≤ (черта председателя − уровень) + 10.
Польза основной базы: ко всем 9 оценкам тренеров клуба прибавляется (уровень − 10).
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import export_state as E  # noqa: E402
import fmmem as M  # noqa: E402
import mod_m8  # noqa: E402

DATA = HERE.parent / "data"
USD = 1.9                                   # £ → $ на экране игры
ASKED = DATA / "board_asked.json"           # все просьбы: дата, что, ответ — для вкладки «Клуб»
WORKS = 0x1629230
START = {1: (0x7648F0, 0xD9), 2: (0x764A50, 0xDA)}      # код базы → (функция игры «начать/оценить», пометка согласия)


STADIUM_FLAG, STADIUM_BUILD = 0xD8, 0x765DD0


def stadium(club):
    """Вместимость, спрос (CLUB+0xF0 обычный, +0xF8 максимальный) и сколько стоят ещё 1000/2000 стоячих мест, £."""
    st = M.u32(M.u32(M.u32(club + 0x68)) + 0x68)
    usual, _, peak = struct.unpack("<3i", M.mem(club + 0xF0, 12))
    k = max(1, M.mem(M.u32(club + 0xDC) + 0xE4, 1)[0])
    # 22.06.2013: у профессионального клуба места сидячие — 1000 стоит $1,54 млн, а сводка писала $142 тыс. (стоячие)
    big, small = (750_000, 125) if M.mem(club + 0xEA, 1)[0] == 1 else (50_000, 50)
    cost = lambda n: (n // 1000 + 1) * (big // k) + n * (small // k)
    return {"capacity": M.u32(st + 0x38), "demand": usual, "demand_max": peak, "limit": M.u32(st + 0x44), "seated": M.u32(st + 0x3C),
            "cost_1000": cost(1000), "cost_2000": cost(2000)}


def price(club, code):
    """Цена работ по мнению самой игры, £ (пробный вызов)."""
    return int(M.get("/call", fn=hex(START[code][0]), this=hex(WORKS), args=f"{hex(club)},1")["ret"], 16)


def monthly_income():
    """Прирост баланса в месяц, £ (data/finance_track.json, последние 60 дней). Разовые скачки (спонсор, стройка стадиона: от £20 000 между соседними
    записями) не считаем: 23.04.2007 пульт писал «−$55 тыс. в месяц», хотя счёт месяц стоял на месте."""
    import datetime
    try:
        t = json.load(open(DATA / "finance_track.json", encoding="utf-8"))
        day = lambda r: datetime.date.fromisoformat(r["date"])
        t = [r for r in t if (day(t[-1]) - day(r)).days <= 60]
        days = (day(t[-1]) - day(t[0])).days
        steps = [b["balance_gbp"] - a["balance_gbp"] for a, b in zip(t, t[1:])]
        return round(sum(s for s in steps if abs(s) < 20_000) / days * 30) if days >= 14 else None
    except Exception:
        return None


BOARD, ASK = 0x1629790, 0x415E60                        # список обращений к совету; «попросить» — то же, что кнопка в Board Room
CODES = {"стадион": 0, "основная": 1, "молодёжная": 2}


CAN = 0x4131B0                                           # «можно ли сейчас просить»: thiscall(совет; код, клуб, 0, 0) → 1 — да
CAN_WHY = {0: "нет просьбы", 2: "идёт смена владельца клуба", 3: "менеджер уходит из клуба", 6: "стадион уже перестраивается",
           7: "основная база уже 20 из 20", 8: "молодёжная база уже 20 из 20 — клуб получил академию", 255: "клуб не передан"}


def can_ask(club, code):
    """Проверка самой игры перед просьбой (её же вызывает экран Board Room). Побочно: при молодёжной базе 20 ставит клубу академию
    (CLUB+0xE0) — другого способа попросить академию в игре нет."""
    r = int(M.get("/call", ro=1, fn=hex(CAN), this=hex(BOARD), args=f"{code},{hex(club)},0,0")["ret"], 16) & 0xFF
    return r == 1, CAN_WHY.get(r, f"код {r}")


def last_request(club, pause=20):
    """(запись клуба у совета, дата последней просьбы, до какого дня ждать или None). Запись 0x412C90: +0x0C кольцо на 10 мест по 8 байт (дата +4),
    +0x14 начало кольца, +0x10 число просьб, +0x19 код последней. 0x415E60: просьбы за 20 дней считаются; тот же код подряд — отказ БЕЗ срока давности."""
    import datetime
    old = int(M.get("/call", fn="0x412c90", this=hex(BOARD), args=hex(club))["ret"], 16)
    if not old:
        return 0, None, None
    n = M.mem(old + 0x10, 1)[0]
    arr, head = M.u32(old + 0x0C), M.mem(old + 0x14, 1)[0]
    ring = [(head + i) % 10 for i in range(min(n, 10))]          # кольцо на 10 дат по 8 байт (0x415610)
    ds = [d for d in (E.fm_date_to_iso(M.u32(arr + 8 * i + 4)) for i in ring) if d] if arr else []
    if not ds:
        return old, None, None
    last = datetime.date.fromisoformat(max(ds))
    free = last + datetime.timedelta(days=pause)
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    return old, last.isoformat(), free.isoformat() if today < free else None


APPROVED = {0: 0x1D, 1: 0x1E, 2: 0x1F}                    # запись клуба у совета: «это мы уже одобрили» (0x410E40, 0x4113B0, 0x411940)


def clear_stale(club):
    """Совет помнит старое согласие и на новую просьбу отвечает «уже одобрили», ничего не начиная (основная база: 20.05 и 09.06.2007 — два таких отказа).
    Если согласие уже исполнено (пометки на стройку нет и ничего не строится) — снимаем. → [код]."""
    import mod_m12
    rec = int(M.get("/call", fn="0x412c90", this=hex(BOARD), args=hex(club))["ret"], 16)
    if not rec:
        return []
    fin = M.u32(club + E.L.CLUB["finance"])
    works = {w["what"] for w in mod_m12.building(club)}
    out = []
    for code, what, flag in ((1, "основная", START[1][1]), (2, "молодёжная", START[2][1])):
        if M.mem(rec + APPROVED[code], 1)[0] == 1 and not M.mem(fin + flag, 1)[0] and what not in works:
            M.write(rec + APPROVED[code], b"\0")
            out.append(code)
    # 24.12.2026: у стадиона та же отметка (0x411940, +0x1D → «уже одобрили»). Город отказывает и поднимает потолок — просим второй раз через 20 дней
    if M.mem(rec + APPROVED[0], 1)[0] == 1 and not M.mem(fin + STADIUM_FLAG, 1)[0] and not expansion(club):
        M.write(rec + APPROVED[0], b"\0")
        out.append(0)
    return out


def ask(what, club_name="FC Baranovichi"):
    """Попросить совет (what: стадион / основная / молодёжная) и, если согласен, начать стройку сразу. Без экрана.
    0x415E60 считает обращения за последние 20 дней и наказывает доверием за ту же просьбу два раза подряд (запись +0x19 — код
    прошлой просьбы), поэтому просим, только когда денег хватает и прошло 20 дней."""
    import fmapi
    M.attach()
    code = CODES[what]
    s = status(club_name)
    short = s["stadium"]["short_gbp"] if code == 0 else next(f["short_gbp"] for f in s["facilities"] if f["code"] == code)
    if short:
        return {"asked": False, "why": f"не хватает £{short:,}"}
    club = E.find_club(club_name)
    stale = clear_stale(club)
    old, last, wait = last_request(club)
    if wait and code and code in stale:                           # прошлый отказ был ложным («уже одобрили») — второй раз 20 дней не ждём
        wait = None
    if wait:
        return {"asked": False, "why": f"прошлая просьба {last}, снова можно с {wait}"}
    ok, why = can_ask(club, code)
    if not ok:
        return {"asked": False, "why": why}
    if old and M.mem(old + 0x19, 1)[0] == code:       # отметка бессрочная: без стирания та же просьба отклоняется всегда, хоть через год
        M.write(old + 0x19, b"\xff")
    yes = int(M.get("/call", fn=hex(ASK), this=hex(BOARD), args=f"{hex(club)},{code}")["ret"], 16) & 0xFF
    book = json.load(open(ASKED, encoding="utf-8")) if ASKED.exists() else []
    book.append({"date": s["date"], "what": what, "agreed": bool(yes)})
    __import__("safe_json").dump(book, ASKED)
    fmapi.log({"type": "decision", "text": f"Попросили совет: {what} — " + ("согласен" if yes else "отказ"), "detail": text(s)})
    return {"asked": True, "agreed": bool(yes), "started": start_now(club_name) if yes else []}


def _works_ahead():
    """Есть ли стройка, о которой этой зимой ещё будем просить (просьбы — раз в 20 дней, любая)."""
    import develop
    try:
        _, _, goal, _ = develop.decide()
        return bool(goal)
    except Exception:
        return True


ASK_WAGES = False


def ask_wages(club_name="FC Baranovichi", send=True):
    """Попросить совет поднять потолок зарплат (код 6, 0x411F00): шанс 10–25 %, успех +5…15 %. Просим, только когда места под новичка нет,
    год прибыльный и просить больше не о чем (стройки — с ноября). Не чаще раза в 20 дней. 06.05.2006: потолок $3 899 при $102 тыс. на счету."""
    # 19.12.2026 (пользователь):
    # отключено. Потолок совет пересчитывает сам раз в год (7–13 февраля)
    if not ASK_WAGES:
        return {"asked": False, "why": "просьбы о потолке зарплат отключены (решение пользователя 19.12.2026)"}
    import fmapi
    import money_plan
    import transfer_list as TL
    import transfers as TR
    M.attach()
    today = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    club = E.find_club(club_name)
    old, last, wait = last_request(club)              # сначала быстрый вопрос: 20 дней не прошли — деньги не считаем (было 13 с впустую)
    if wait:
        return {"asked": False, "why": f"прошлая просьба {last}, снова можно с {wait}"}
    # 17.10.2006: просили только при < 10 % свободного → после роста потолка перестали, а на зиму готовы прийти шестеро с уровнем 90–117.
    # Просим, пока свободно меньше трети потолка; в ноябре — январе уступаем очередь стройке, если она ещё впереди
    # 18.12.2026 (пользователь, цель — Лига чемпионов): раньше просили только (TL.poor) — с ростом
    # счёта просьбы прекратились, а покупки упираются в потолок ($2 500 свободно при кандидатах в центр за $4–7 тыс.). Теперь — по месту
    if TR.free_room(json.load(open(TR.SENT, encoding="utf-8")) if TR.SENT.exists() else {}) > TL.budget()[1] / 3:
        return {"asked": False, "why": "не нужно"}
    if today[5:7] in ("11", "12", "01") and _works_ahead():
        return {"asked": False, "why": "сначала просьба о стройке"}
    if not money_plan.can_spend(cost_usd=10_000):
        return {"asked": False, "why": "денег до весны мало — потолок не поднимаем"}
    if int(M.get("/call", ro=1, fn=hex(CAN), this=hex(BOARD), args=f"6,{hex(club)},1,0")["ret"], 16) & 0xFF != 1:
        return {"asked": False, "why": "игра просьбу сейчас не принимает"}
    if not send:
        return {"asked": False, "why": "попросили бы"}
    if old and M.mem(old + 0x19, 1)[0] == 6:          # та же просьба подряд иначе отклоняется навсегда (см. ask)
        M.write(old + 0x19, b"\xff")
    was = TL.budget()[1]
    yes = int(M.get("/call", fn=hex(ASK), this=hex(BOARD), args=f"{hex(club)},6")["ret"], 16) & 0xFF
    cap = TL.budget()[1]
    fmapi.log({"type": "decision", "text": "Попросили совет поднять потолок зарплат — " + ("согласен" if cap > was else "отказ"),
               "detail": f"${was:,} → ${cap:,} в месяц; ответ {yes}"})
    return {"asked": True, "agreed": cap > was, "cap": cap}


def expansion(club):
    """Идущая стройка стадиона из памяти → {"seats": мест в работе, "reseat": стоячие меняют на сидячие, "add": прибавка, "ready": дата, "after":
    мест после стройки} или None. STADIUM_EXPANSION — список [WORKS+0x18] (+4 данные, +8 число), запись создаёт 0x765230: +4 сидячих, +8 стоячих,
    +0xC замена стоячих сидячими, +0xD подогрев, +0x14/+0x16 день и год готовности, +0x18 клуб, +0x24/+0x28 закрыто на время стройки."""
    import datetime
    L = M.u32(WORKS + 0x18)
    d, n = struct.unpack("<2I", M.mem(L + 4, 8))
    for i in range(min(n, 5000)):
        o = M.u32(d + 4 * i)
        b = M.try_mem(o, 0x1C) if o else None
        if b and struct.unpack_from("<I", b, 0x18)[0] == club:
            day, year = struct.unpack_from("<2H", b, 0x14)
            sit, stand = struct.unpack_from("<2i", b, 4)
            add = 0 if b[0xC] else sit + stand
            shut = sum(struct.unpack("<2i", M.mem(o + 0x24, 8)))
            now = M.u32(M.u32(o + 0x2C) + 0x38)
            return {"seats": sit + stand, "reseat": bool(b[0xC]), "add": add, "after": now + shut + add,
                    "ready": (datetime.date(year, 1, 1) + datetime.timedelta(day)).isoformat()}
    return None


def works_text(x):
    return (f"Стадион: {x['seats']} стоячих мест меняют на сидячие к {x['ready']}" if x["reseat"] else f"Стадион расширяется: +{x['add']} мест к {x['ready']}") + f", станет {x['after']}"


def start_now(club_name="FC Baranovichi"):
    """Пользователь 15.12. Совет согласился (пометка стоит) →
    та же функция игры, что в конце сезона, и пометка снимается, чтобы не заплатить второй раз."""
    import fmapi
    M.attach()
    club = E.find_club(club_name)
    fin = M.u32(club + E.L.CLUB["finance"])
    # 23.09 ИСПРАВЛЕНО: согласие исполняет 0x765DD0 — и стадион, и базы (+2 уровня за 90–180 дней, денег за базу НЕ списывает, пометку
    # снимает сама). Прежние 0x7648F0 / 0x764A50 (£100 000 и выше) — это вложения НОВОГО ВЛАДЕЛЬЦА клуба, BOARD_TAKEOVER_MANAGER.
    flags = {"стадион": STADIUM_FLAG, "основная база": START[1][1], "молодёжная база": START[2][1]}
    asked = [n for n, f in flags.items() if M.mem(fin + f, 1)[0] == 1]
    if not asked:
        return []
    before = struct.unpack("<i", M.mem(fin + 4, 4))[0]
    had = expansion(club)
    # 24.11.2013: 0x765DD0 — ГОДОВАЯ процедура клуба, в конце она платит дивиденды акционерам (0xB98EA0, строка +0xF8). Наши лишние вызовы 03.11 и
    # 24.11 сняли £1 959 500 и £1 742 282. Дивиденды игра платит сама раз в год; на время нашего вызова их закрывает её же отметка +0xC (0x767E2E)
    mark, paid = M.mem(fin + 0xC, 1), M.u32(fin + 0xF8)
    M.write(fin + 0xC, b"\x01")
    try:
        M.get("/call", fn=hex(STADIUM_BUILD), this=hex(WORKS), args=hex(club))
    finally:
        M.write(fin + 0xC, mark)
    if M.u32(fin + 0xF8) != paid:
        fmapi.log({"type": "alert", "text": "Стройка сразу: клуб заплатил дивиденды", "detail": f"£{M.u32(fin + 0xF8) - paid:,}"})
    after = struct.unpack("<i", M.mem(fin + 4, 4))[0]
    left = [n for n, f in flags.items() if M.mem(fin + f, 1)[0] == 1]
    done = [(n, before - after, before, after) for n in asked if n not in left]
    # 03.11.2013: просили базу, а та же функция игры сама начала и стадион: 5 250 стоячих мест меняет на сидячие за £344 250
    new = expansion(club) if not had else None
    if new:
        done = [(n, 0 if n != "стадион" else c, b, a) for n, c, b, a in done]
        if "стадион" not in [n for n, *_ in done]:
            done.append(("стадион", before - after, before, after))
        fmapi.log({"type": "decision", "text": works_text(new), "detail": f"цена £{before - after:,}; до конца стройки мест меньше обычного"})
    fmapi.log({"type": "alert" if left else "decision", "text": "Стройка сразу: " + (", ".join(n for n, *_ in done) or "не началась"),
               "detail": f"£{before:,} → £{after:,}" + (f"; осталась пометка: {left}" if left else "")})
    return done
KINDS = {  # код запроса: (название, смещение уровня, порог денег, [(репутация >, уровень <)], богатство, прибавка к случаю)
    1: ("основная база", 0xEB, lambda lv: (lv + 2) * 125_000, [(8500, 20), (4750, 15), (3250, 10)], 1_250_000, 10),
    2: ("молодёжная база", 0xE1, lambda lv: lv * 300_000 + 250_000, [(9000, 20), (6000, 15), (3250, 8)], 2_500_000, 12),
}


def status(club_name="FC Baranovichi"):
    M.attach()
    club = E.find_club(club_name)
    bal = struct.unpack("<i", M.mem(M.u32(club + E.L.CLUB["finance"]) + 4, 4))[0]
    rep = struct.unpack("<h", M.mem(M.u32(M.u32(club + 0x68)) + 0x6C, 2))[0]
    inc = monthly_income()
    out = {"income_month_gbp": inc, "date": E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), "balance_gbp": bal, "reputation": rep, "facilities": []}
    for code, (name, off, need, reps, rich, _) in KINDS.items():
        lv = M.mem(club + off, 1)[0]
        need = lambda lv, code=code: mod_m8.threshold(code, lv)      # мод M8: порог, который действует сейчас
        enough = bal >= need(lv)
        sure = enough and (any(rep > r and lv < m for r, m in reps) or (bal > rich and lv < 6))
        out["facilities"].append({"code": code, "name": name, "level": lv, "need_gbp": need(lv), "short_gbp": max(0, need(lv) - bal),
                                  "price_gbp": price(club, code), "months": round((need(lv) - bal) / inc, 1) if inc and inc > 0 and need(lv) > bal else 0,
                                  "verdict": "согласятся" if sure else "возможно (случай)" if enough else "откажут: нет денег"})
    import mod_m12
    works = {w["what"]: w for w in mod_m12.building(club)}
    for f in out["facilities"]:                                      # 16.12 (пользователь): что уже строится
        w = works.get(f["name"].split()[0])
        f.update(ready=w["ready"] if w else None, plus=w["plus"] if w else None)
    st = stadium(club)
    t = mod_m8.stadium_threshold()
    out["stadium"] = {**st, "need_gbp": t, "short_gbp": max(0, t - bal)}
    return out


def text(s):
    d = lambda gbp: f"${round(gbp * USD / 1000):,}K"
    import honest as H
    if H.on():                                        # честная игра: цена, содержание и условия — по HONEST.md
        (m, y), rep = (f["level"] for f in s["facilities"]), s["reputation"]
        cost = H.price(m, y)
        return (f"На счету {d(s['balance_gbp'])}. Базы {m} и {y} из 20 (репутация {rep}: выше её порога совет решает случаем). +2 уровня одной базе — ${cost:,}, "
                f"содержание ${H.monthly(m, y):,} → ${H.monthly(min(20, m + 2), y):,} в месяц; просим в ноябре–январе, когда на счету от ${round(1.5 * cost):,} "
                f"и год прибыльный. Стадион {s['stadium']['capacity']} мест при спросе {s['stadium']['demand']}: +1000 — {d(s['stadium']['cost_1000'])}; строим круглый год, следующую стройку — после окончания текущей.")
    return f"На счету {d(s['balance_gbp'])}, прирост {d(s['income_month_gbp'] or 0)} в месяц. " + " ".join(
        f"{f['name'].capitalize()} {f['level']}/20: улучшение после согласия совета бесплатно; совет согласится, когда на счету {d(f['need_gbp'])}"
        + (f" — не хватает {d(f['short_gbp'])}, это ~{f['months']:.0f} мес." if f["short_gbp"] else " — денег хватает.") for f in s["facilities"]) + (
        f" Стадион {s['stadium']['capacity']} мест при спросе {s['stadium']['demand']}: +1000 стоячих — {d(s['stadium']['cost_1000'])}, +2000 — "
        f"{d(s['stadium']['cost_2000'])}; совет согласится при {d(s['stadium']['need_gbp'])}"
        + (f", не хватает {d(s['stadium']['short_gbp'])}." if s["stadium"]["short_gbp"] else " — денег хватает."))


def check():
    s = status()
    __import__("safe_json").dump(s, DATA / "facilities.json")
    import fmapi
    ready = [f for f in s["facilities"] if not f["short_gbp"] and not f["ready"] and f["level"] < 20]
    if __import__("honest").on():                     # решает develop.run по honest.may, а не порог совета
        ready = []
    if not ready and any(f["ready"] for f in s["facilities"]):
        fmapi.log({"type": "review", "text": "Базы строятся: " + ", ".join(f"{f['name']} {f['level']} → {f['level'] + f['plus']} к {f['ready']}" for f in s["facilities"] if f["ready"]), "detail": text(s)})
        return s
    _, last, wait = last_request(E.find_club("FC Baranovichi"))
    if ready and wait:                                # 28.10: каждый день «пора просить», хотя просить ещё нельзя
        fmapi.log({"type": "review", "text": f"Базы: денег хватает, просим совет с {wait}", "detail": f"прошлая просьба {last}. " + text(s)})
        return s
    fmapi.log({"type": "alert" if ready else "review",
               "text": "Базы: пора просить совет — " + ", ".join(f["name"] for f in ready) if ready else "Базы: просить совет рано",
               "detail": text(s)})
    return s


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.argv[1:2] == ["ask"]:
        print(ask(sys.argv[2]))
    elif sys.argv[1:] == ["start"]:
        print(start_now() or "совет ещё ничего не согласовал")
    else:
        print(text(check()))
