"""Покупка дешёвых белорусов, которые сильнее наших (16.12; аренды отклонили: игроки там в основе, зато продают за тысячи долларов).
  python transfers.py prices   → data/transfers.json: кто согласен, сколько стоит, кого брать
Отбор — loans.find (интерес, 34 человека), но интерес к ПЕРЕХОДУ (третий параметр 0); цена — строка игры «currently valued at $X»."""
import json
import re
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import loans as L            # noqa: E402
import rating as R           # noqa: E402
import scout as SC           # noqa: E402
import willing as W          # noqa: E402

OUT = HERE.parent / "data" / "transfers.json"


def to_transfer():
    """Экран предложения помнит прошлый тип (после аренды — Loan, и цены в тексте нет) → вернуть Transfer."""
    import fmui as U
    import transfer_offer as T
    o = T._screen()
    if M.mem(o + T.MODE_OFF, 1)[0] != 1:
        b = [x for x in U.buttons(["POPUP_BUTTON"]) if x["abs"] != (0, 0) and {"Transfer", "Loan"} <= {t for t, _, _ in U.popup_items(x["addr"])}]
        U.choose(b[0]["addr"], "Transfer")
        time.sleep(1.2)


def price(uid, pv=None):
    """{value} из памяти: оценка игрока £ (+0x24) × 1,9, с округлением, как на экране предложения (сверено на 12 игроках 22.07.2006).
    Раньше открывали экран предложения у 14 игроков подряд только ради цены — 3 минуты (пользователь)."""
    pv = pv or SC.by_uid(uid)
    if not pv:
        return {"error": "игрок не найден"}
    usd = struct.unpack("<i", M.mem(pv + 0x24, 4))[0] * 1.9
    step = 1000 if usd < 5000 else 2500 if usd < 25000 else 5000
    return {"value": max(1000, round(usd / step) * step) if usd > 0 else 0}


def price_screen(uid):
    """{value, wage, club_says} с экрана предложения; ничего не отправляет. Для сверки вручную."""
    import fmui as U
    import transfer_offer as T
    U.open_person(uid)
    time.sleep(1.0)
    try:
        if not U.person_action("Make An Offer"):
            return {"error": "Make An Offer отклонено"}
    except LookupError:                                # 24.01: наше предложение уже в работе — пункта в меню нет
        return {"error": "предложение уже в работе"}
    for _ in range(8):
        time.sleep(0.4)
        if T._screen():
            break
    else:
        return {"error": "экран предложения не открылся"}
    to_transfer()
    tx = " ".join(T.texts())
    v = re.search(r"valued at \$([\d,.]+)(K|M)?", tx)
    return {"value": round(float(v[1].replace(",", "")) * {"K": 1e3, "M": 1e6}.get(v[2], 1)) if v else None,
            "listed": "listed for" in tx and "not currently" not in tx, "budget": (re.search(r"transfer budget of \$([\d,.KM-]+)", tx) or [0, None])[1]}


def find(top=14):
    r = L.find()
    gd, sq = R.squad()
    uid2 = {}
    for pv, (u, *_) in SC.index().items():
        uid2[u] = pv
    c = [x for x in r["list"] if x["uid"] in uid2]
    for x, i in zip(c, W.ask([uid2[x["uid"]] for x in c])):
        x["interest_buy"] = i
    busy = {int(u) for u, v in (json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}).items() if v.get("sent") and not v.get("over")}
    yes = [x for x in c if x["interest_buy"] is not None and x["interest_buy"] >= W.MIN_INTEREST and x["uid"] not in busy]
    yes.sort(key=lambda x: -(x["team_gain"] or 0))
    for x in yes[:top]:
        x.update(price(x["uid"], uid2[x["uid"]]))
    res = {"date": gd, "list": yes}
    __import__("safe_json").dump(res, OUT)
    return res


SENT = HERE.parent / "data" / "transfers_sent.json"
SHARE, WAIT_DAYS, AGAIN, MAX_BUYS = 0.30, 12, 60, 10
REPLY_DAYS = 60              # отказ позже — письмо уже о другой сделке с этим игроком
KEY_SHARE, KEY_BUY_GAIN = 0.45, 1.5      # 22.12.2026: ключевое усиление основы — до 45 % счёта (прогноз money_plan проверяется всё равно)     # 18.12.2026 («усиливаться максимально»): было 20 % счёта и 5 покупок; запас держит money_plan        # доля счёта на покупки; ждём ответа; повтор отказавшим; покупок за окно
ADD_FUNDS = 0x40                                            # CLUB_FINANCE, слот 16: «выделить на трансферы» — им же пользуется совет (0x412300)


def budget_usd():
    import export_state as E
    fin = M.u32(E.find_club("FC Baranovichi") + 0x118)
    return struct.unpack("<i", M.mem(fin + 0x30, 4))[0] * 1.9, struct.unpack("<i", M.mem(fin + 4, 4))[0] * 1.9, fin


def tight_wages(sent=None, share=0.1):
    """Небогатый клуб, и под потолком зарплат свободно меньше десятой части: сильные новички с рынка не поместятся."""
    import transfer_list as TL
    if not TL.poor():
        return False
    if sent is None:
        sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    return free_room(sent) < share * TL.budget()[1]


DEAL_FACTOR = 2      # замерено на своей игре: за заявку $159 000 со счёта ушло $318 000, так было во всех сделках. Спишется ровно заявка — поставить 1


def real(usd=1):
    """Во что покупка обходится клубу на самом деле. Игру не меняем — считаем настоящую цену: бюджет, потолок цены, выгоду."""
    return usd * DEAL_FACTOR


def pending_usd():
    """Сколько уже обещано по заявкам, чьи игроки ещё не пришли (27.02: на Демидчика «not enough funds» — бюджет выделяли на каждую заявку отдельно)."""
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    # 22.12.2026: Дащук и Метлицкий (подписаны 09.01.2016 и 15.12.2015) в дубле — «here» брал только основу, и $744 000 полгода числились
    # обещанными: Гусейнову (DL, +1,9) не хватало трансферного бюджета. Наши — из основы и дубля
    _, sq = R.squad(mode="fast", reserves=True)
    here = {struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0] for p in sq}
    # 03.04.2006: заявка на Дмсона (уровень 100, $9 тыс.) съела весь бюджет, а контракт ему не по карману → при малом месте такие не считаем
    hopeless = tight_wages(sent)
    # 22.12.2026: записи 2014–2015 (Цигалко, Денисевич — пришли и потом ушли; Елич, Мицевски — сделка молча кончилась) держали $584 000.
    # Сделка решается за недели: старше PENDING_DAYS — не обещанные деньги
    import datetime
    import export_state as E
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    fresh = lambda v: 0 <= (today - datetime.date.fromisoformat(str(v.get("date"))[:10])).days <= PENDING_DAYS if v.get("date") else False
    return sum(real(v.get("usd") or 0) for u, v in sent.items() if v.get("sent") and not v.get("over") and int(u) not in here and fresh(v)
               and not (hopeless and v.get("market")))


PENDING_DAYS = 60


def base_fund(spent=0):
    """Сколько $ должно остаться на счету сейчас, чтобы в ноябре хватило на базу (пользователь: сначала базы). 13.03.2007: спонсор платит в феврале, базы
    строим в ноябре — январе, а между ними ключевая покупка (Азовский, на деле $318 000) съела стройку. Счёт к 1 ноября = счёт сейчас + матчи дома −
    месячные расходы; чего не заработаем до ноября — держим. База уже 20/20 или стройка этой зимы сделана → 0."""
    import datetime
    import develop as D
    import fixtures as F
    import honest as H
    main, youth, _ = H.levels()
    if min(main, youth) >= 20:
        return 0
    today = datetime.date.fromisoformat(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
    done = json.load(open(D.PLAN, encoding="utf-8")).get("done", []) if D.PLAN.exists() else []
    if today.month in (11, 12, 1) and any(x["what"] != "стадион" and (today - datetime.date.fromisoformat(x["date"])).days < 120 for x in done):
        return 0
    mp = json.load(open(Path(__file__).resolve().parent.parent / "data" / "money_plan.json", encoding="utf-8"))
    nov = datetime.date(today.year, 11, 1)
    flow = 0
    if today < nov and today.month > 1:
        spend = -mp["drift_month"] if mp.get("drift_month") is not None else mp["players_month"] + mp["staff_month"] + mp["other_month"] - mp["tv_month"]      # по факту счёта точнее
        games = sum(1 for x in F.fixtures() if x.get("home") and today <= datetime.date.fromisoformat(str(x["date"])[:10]) < nov)
        flow = mp["per_home_game"] * games - spend * (nov - today).days / 30.4
    need = H.need_cash(main, youth)
    if budget_usd()[1] - spent + flow < need:         # spent — стадион в феврале–марте: останется ли на базу к ноябрю; 20.05.2007: $498 тыс. к ноябрю не накопить и без трат — держим на стадион и зиму до спонсора
        import board_requests as B                    # (февраль), остальное не запираем
        stadium = B.status("FC Baranovichi")["stadium"]["cost_1000"] * 1.9
        stadium = stadium if stadium <= budget_usd()[1] + flow else 0      # 22.06.2013: у профи 1000 мест — $1,54 млн; не по карману — не копим
        need = (0 if spent else stadium) + mp_reserve() + 3 * max(0, -(mp.get("drift_month") or 0))
    return max(0, round(need - flow))


def mp_reserve():
    import money_plan
    return money_plan.RESERVE_USD


FEES_FROM = 2014             # с какого годового пересчёта бюджета зарплат снова платим клубам за игроков
_HOLD_DAY = {}


def fees_hold():
    """17.07.2013, пользователь. → True: клубам за игроков не платим (свободных агентов берём). Пересчёт — CLUB_FINANCE +0x2D2, год обзора."""
    import wage_year
    try:
        return struct.unpack("<H", M.mem(wage_year.finance() + 0x2D2, 2))[0] < FEES_FROM
    except Exception:
        return True


def allow(need_usd, gain=0.0, going=False):
    """Мод M10. В игре совет не даёт денег на трансферы, пока на счету меньше £2 500 000 (0x412300) — маленькому клубу никогда, хоть игрок стоит
    $5 000. Выделяем той же функцией игры, но не больше SHARE счёта и только если прогноз (money_plan) терпит."""
    import fmapi
    import money_plan
    if need_usd > 0 and not going and fees_hold():
        day = M.u32(R.ES.CURRENT_DATE)
        if _HOLD_DAY.get("day") != day:                # одной строки в день хватит
            _HOLD_DAY["day"] = day
            fmapi.log({"type": "review", "text": "Трансферы: за игроков клубам не платим", "detail": f"деньги держим до пересчёта бюджета зарплат в феврале {FEES_FROM}; они идут на базы и стадион"})
        return False
    need_usd = real(need_usd) + pending_usd()          # pending — уже настоящими деньгами
    have, bal, fin = budget_usd()
    add = need_usd - max(have, 0) if have > 0 else need_usd - have
    if add <= 0:
        return True
    # 22.12.2026 (Гусейнов, DL +1,9 — главная дыра; клуб хочет ~$1,11 млн при счёте $3,24 млн): ключевому усилению — до KEY_SHARE счёта
    share = KEY_SHARE if gain >= KEY_BUY_GAIN else SHARE
    if need_usd > share * bal or not money_plan.can_spend(gain=9, cost_usd=need_usd):
        fmapi.log({"type": "review", "text": "Трансферы: на покупки денег не выделяем", "detail": f"нужно ${need_usd:,.0f}, на счету ${bal:,.0f}"})
        return False
    import wage_year                                   # 22.12.2026: обычная крупная покупка ждёт пересчёта бюджета зарплат (14 февраля), ключевая — нет
    why = None if going or gain >= KEY_BUY_GAIN else wage_year.wait(need_usd)      # going — сделка уже идёт: доводим
    if why:
        fmapi.log({"type": "review", "text": "Трансферы: покупку откладываем", "detail": why})
        return False
    M.get("/call", fn=hex(M.u32(M.u32(fin) + ADD_FUNDS)), this=hex(fin), args=str(round(add / 1.9) + 1))
    now = budget_usd()[0]
    fmapi.log({"type": "system", "text": f"Мод M10: совет выделил на трансферы ${add:,.0f}", "detail": f"бюджет ${have:,.0f} → ${now:,.0f}; счёт ${bal:,.0f}"})
    return now >= need_usd - 2


BUDGET_PER_POINT, BUDGET_MAX = 0.2, 0.5         # доля свободного трансферного бюджета за пункт прибавки; больше половины на одного — нет


def spendable():
    """Сколько $ можно пустить на игроков: бюджет совета или, если больше, доля SHARE счёта сверх копилки на базу (совет добавит, allow)."""
    have, bal, _ = budget_usd()
    return max(0.0, max(have, min(SHARE * bal, bal - base_fund())) - pending_usd())


CL_PRIZE_USD = 7_800_000                         # выход в группу ЛЧ: £3,03 млн участие + £1,12 млн ТВ (0xCBCDD0, 0xCBD240)
GOALS_PER_POINT = 0.073                          # мячей за матч на пункт прироста основы: 0,8 мяча на пункт среднего уровня XI (forecast_fit) / 11
CL_CHANCE_PER_GOAL = 0.25                        # три раунда по два матча, разброс суммы ≈ 2,3 мяча, шанс пройти все три ≈ 0,15 → +0,25 на мяч
CL_LAST = (8, 10)                                # после третьего раунда отбора прибавка к выходу в группу уже не поможет


def cl_group(gd):
    """После CL_LAST мы всё ещё в Лиге чемпионов: ждём ответный матч третьего раунда (22.08) или вышли в группу. 13.06.2014 (probe/sell280.py): после 10 августа
    сила состава «для ЛЧ» ничего не стоила — и 25.08, перед группой, правило продавало шестерых с контрактом до 30.11 (−2,8 пункта, $1,26 млн), хотя
    пять из шести матчей группы — до 30.11; и усиливаться под группу в конце августа было незачем. Цена пункта в группе та же, что в отборе: победа
    £414 тыс. и 1/8 финала £1,5 млн → ≈ $130 тыс. против $142 тыс."""
    import datetime
    d = datetime.date.fromisoformat(str(gd)[:10])
    if not CL_LAST < (d.month, d.day) <= (12, 10):
        return False
    try:
        import next_league
        import squad_register
        st = next_league.cl_status()[0]
        return st is not None and (st >= 1 or d.month == 8 and squad_register.tie_open(d))
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Лига чемпионов: в группе ли мы — не прочитано", "detail": repr(e)[:150]})
        return False


def cl_worth(gain):
    """07.06.2010: сколько настоящих $ стоит прирост основы ради выхода в группу ЛЧ. Прогон окна всухую: единственного согласного на усиление
    (Санчес, MC 134, +0,5) клуб отдаёт за $35 106, а потолок был $31 113 — не позвали бы. Считается только чемпиону прошлого сезона
    (TEAM +0x60 == 1), с декабрьского окна до конца отбора."""
    try:
        import export_state as E
        import datetime
        day = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
        place = M.mem(M.u32(M.u32(E.find_club("FC Baranovichi") + 0x68)) + 0x60, 1)[0]
        if (place != 1 or not (day.month, day.day) <= CL_LAST) and not cl_group(day.isoformat()):
            return 0.0
        return CL_PRIZE_USD * CL_CHANCE_PER_GOAL * GOALS_PER_POINT * max(0.0, gain or 0)
    except Exception:
        return 0.0


KEEP_YEARS = 2                                   # сильного в возрасте 22+ удерживаем два сезона: дольше контракт не подписывает; до 21 — четыре


_GAINS = {}


def season_gains(uid, team_gain):
    """Прирост основы к каждому отбору ЛЧ (июль), который игрок проведёт у нас по контракту: [нынешний, …, к концу контракта].
    24.12.2026 (27.02.2014): пользу считали за два сезона — так было в 2012-м, когда к нам шли на 1,5–2,5 года; теперь подписывают 2,5–3,5 (срок —
    contracts.fit_years). И прирост брали нынешний на все годы, хотя растут и он, и наши: через три года — prospects.long_value, между — по прямой.
    Уходящих в течение года (market.leaving) в составе будущего нет."""
    import contracts as C
    import market
    import prospects as P
    import scout as SC
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    key = (int(uid), round(team_gain or 0, 2), gd)
    if key not in _GAINS:
        now = max(0.0, team_gain or 0)
        age = C.age_of(int(uid)) or 25
        try:
            pa = struct.unpack("<h", M.mem(SC.by_uid(int(uid)) + 0x16, 2))[0]
            last = C.end_after(C.fit_years(C.term(age, pa, uid=int(uid)), int(uid), gd, bold=True)[0], gd)
            n = max(1, last - int(gd[:4]) + (1 if (int(gd[5:7]), int(gd[8:10])) <= CL_LAST or int(gd[5:7]) == 8 and cl_group(gd) else 0))
            _, sq = R.squad(mode="fast", reserves=True)
            gone = market.leaving(sq, gd, market.YEAR)
            later = P.long_value(uid, [p for p in sq if p["name"] not in gone] + market.arriving(gd, {p["ptr"] for p in sq} | {SC.by_uid(int(uid))}), gd, deep=True)["later"]
            _GAINS[key] = [round(max(0.0, now + (later - now) * k / P.YEARS), 2) for k in range(n)]
        except Exception as e:
            __import__("fmapi").log({"type": "alert", "text": f"Польза по сезонам не посчитана: {uid}", "detail": repr(e)[:150]})
            _GAINS[key] = [now] * (4 if age <= 21 else KEEP_YEARS)
    return _GAINS[key]


def brings(uid, team_gain):
    """22.12.2012: за Стояновича (DR 153/176, +1,5) предложили $2,94 млн — со счёта ушло бы $5,9 млн из $13,7 млн, а контракт он хотел до ноября 2014-го.
    Потолок был только долей счёта (KEY_SHARE), и чем больше денег, тем дороже один и тот же пункт. Сколько $ принесёт покупка: прирост основы × цена
    пункта в шансе на группу ЛЧ × GOAL (ЛЧ — цель карьеры) × сезоны у нас + средняя выручка от продажи (market.RESALE_SHARE ценника через год)"""
    import contracts as C
    import market
    import outgrown
    import price_matrix
    import scout as SC
    age = C.age_of(int(uid)) or 25
    ca, pa = struct.unpack("<2h", M.mem(SC.by_uid(int(uid)) + 0x14, 4))
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    point = CL_PRIZE_USD * CL_CHANCE_PER_GOAL * GOALS_PER_POINT * outgrown.GOAL
    gains = season_gains(uid, team_gain)
    back = market.RESALE_SHARE * (price_matrix.tag({"name": uid, "ca": ca, "pa": pa, "age": age + max(1, len(gains) - 1), "position_raw": R.ES.read_player(SC.by_uid(int(uid)), gd).get("position_raw")}, gd) or 0) if age <= market.RESALE_AGE else 0
    return round(point * sum(gains) + back)


def regret(head):
    """Письмо «X set to sign»: купленный ради основы стоит дороже, чем принесёт (brings), → (имя, почему) или None."""
    import datetime
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    for u, v in sent.items():
        if v.get("market") and v.get("team_gain") and not v.get("free") and v.get("sent") and not v.get("over") and about(v["name"], head) \
                and 0 <= (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(v["date"])).days <= 60:
            cost, good = real(v.get("agreed_usd") or v.get("usd") or 0), brings(u, v["team_gain"])
            if cost > STRETCH * good:
                v["over"] = f"отменили сами: со счёта ушло бы ${cost:,.0f}, а принесёт ≈${good:,}"
                save_sent(sent)
                return v["name"], v["over"]
    return None


WAGE_YEARS = 2.5            # на столько лет в среднем подписывают новичка (contracts.fit_years 14.05.2014: 2,5)


def coming_wages():
    """Зарплаты $ в месяц тех, кого позвали и кто ещё не приехал: названный запрос или расчёт игры, не больше нашего потолка."""
    import datetime
    import wage_ask
    today = datetime.date.fromisoformat(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
    book = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    here = {struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0] for p in R.squad(mode="fast", reserves=True)[1]}
    out = 0
    for u, v in book.items():
        if not v.get("sent") or v.get("over") or int(u) in here or not 0 <= (today - datetime.date.fromisoformat(str(v["date"])[:10])).days <= PENDING_DAYS:
            continue
        pv = SC.by_uid(int(u))
        w = (v.get("contract") or {}).get("want") or (wage_ask.ask(pv) if pv else None) or v.get("max_wage") or 0
        out += min(w, v.get("max_wage") or w)
    return out


def idle_usd():
    """Сколько $ на счету лежит без дела: счёт − копилка на базы − две стройки стадиона (за год) − полгода расходов. 24.12.2026 (13.04.2014): на счету
    $37,7 млн, прогноз на год вперёд ровный, а совет в феврале отдаёт до $4 млн акционерам, если счёт больше репутации × £3 000 (0x765DD0)."""
    import board_requests as B
    mp = json.load(open(HERE.parent / "data" / "money_plan.json", encoding="utf-8"))
    build = 2 * B.stadium(R.ES.find_club("FC Baranovichi"))["cost_2000"] * 1.9
    # 14.05.2014 (репетиция июля, probe/run270.py): pending_usd уже настоящими деньгами, а его умножали на real ещё раз — ставка $607 тыс. за Кресича убирала $2,4 млн
    # 14.05.2014: зарплаты позванных из остатка не вычитали — Саймон (MC 163/173) просит $149 583 в месяц, и каждому следующему доставалось бы столько же.
    # Вычитаем их за WAGE_YEARS и спад счёта по прогнозу (money_plan.low_usd) за те же годы
    build += 12 * WAGE_YEARS * coming_wages() + WAGE_YEARS * max(0, mp.get("balance_usd", 0) - mp.get("low_usd", mp.get("balance_usd", 0)))
    return max(0.0, budget_usd()[1] - pending_usd() - base_fund() - build - 6 * (mp["players_month"] + mp["staff_month"] + mp["other_month"]))


YEAR_POINTS_MIN = 3.0       # меньше за год не считаем — иначе один слабый новичок получил бы все лежащие деньги


def year_points():
    """Сколько пунктов основы рынок приносит за год: среднее по нашим предложениям за два года (05.2012–05.2014 — 12,85, по 6,4 в год)."""
    import datetime
    today = datetime.date.fromisoformat(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
    book = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    near = [v for v in book.values() if v.get("market") and v.get("sent") and 0 <= (today - datetime.date.fromisoformat(v["date"])).days <= 730]
    return max(YEAR_POINTS_MIN, sum(max(0.0, v.get("team_gain") or 0) for v in near) / 2)


def idle_worth(team_gain):
    """Сколько из лежащих денег приходится на прирост team_gain: поровну на каждый пункт, которого основе не хватает до цели (market: «слабые
    позиции», где на поле двое — дважды). Кудрявцев (DR 159/179, +1,2) стоил $1,5 млн при «принесёт» $1,0 млн — не звали, а деньги лежали.
    05.05.2014: делили на все 22,8 недостающих пункта, а за год покупаем 6,4 (year_points): счёт за год вырос с $13 до $37 млн, и Ковачевич (DC 178/191, +1,76)
    не проходил. Лежащее — на то, что успеем купить за год; каждая покупка уменьшает idle_usd, поэтому следующему достаётся меньше"""
    try:
        holes = json.load(open(HERE.parent / "data" / "market.json", encoding="utf-8"))["holes"]
        miss = sum(h[4] * (2 if h[0] in ("DC", "MC", "FC") else 1) for h in holes)
        return round(idle_usd() * min(1.0, max(0.0, team_gain or 0) / min(miss, year_points()))) if miss > 0 else 0
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Лежащие деньги не посчитаны", "detail": repr(e)[:150]})
        return 0


def deal_price_cap(x):
    """Потолок цены по записи о сделке: gain там бывает ценностью или производной от ставки (market, prospects), поэтому поправка на ЛЧ —
    только по отдельному полю team_gain (прирост основы)."""
    cap = max(price_cap(x.get("gain") or x.get("team_gain")), price_cap(x["team_gain"], team=True) if x.get("team_gain") else 0)
    return min(cap, round(x["worth"] / real())) if x.get("worth") is not None else cap


def price_cap(gain, team=False):
    """Сколько готовы заплатить клубу за игрока с прибавкой gain (18.12.2026, пользователь). Было только PER_GAIN × wealth ×
    gain ($16 000 за пункт): Васкес (+1,1) — $19 000 при потолке $17 920, Стеванович — $65 000 при $32 000, а бюджет
    $373 000 стоял почти нетронутым. Теперь — не меньше доли свободного бюджета (бюджет − обещанное): 20 % за пункт, до 50 %."""
    base = PER_GAIN * wealth() * (gain or 0)
    if team:                                         # gain — прирост основы, а не ценность таланта
        base = max(base, min(cl_worth(gain), SHARE * budget_usd()[1]))
    # 20.02.2009: на счету $589 тыс., копилка на базу $90 тыс., а потолок считали от бюджета совета ($92 тыс.) — Сицяка (MR 120, основа +0,9)
    # не позвали: клуб хочет $6 900 при потолке $5 600. Недостающее совет выделяет из счёта (allow, до SHARE) → и потолок от этих денег
    try:
        free = spendable()
    except Exception:
        free = 0.0
    return round(max(base, free * min(BUDGET_MAX, BUDGET_PER_POINT * max(0.0, gain or 0))) / real())      # ставка: клубу уйдёт real(ставка)


def wealth():
    """Во сколько раз можно платить больше базовых цен: счёт / $190 тыс., от 1 до 4 (14.02.2007: спонсор Высшей лиги, $781 тыс.)."""
    return min(4.0, max(1.0, budget_usd()[1] / 190000))


def worth(x, g, rich=None):
    """Прирост основы с поправками: молодой с запасом — дороже, за 31 год — дешевле, цена — минус."""
    young = (0.6 if x["pa"] >= x["ca"] + 10 else 0) + (1.0 if x["pa"] >= 125 and x["ca"] >= 85 else 0) if x["age"] <= 24 else 0
    return g + young - 0.35 * max(0, x["age"] - 31) - real(x.get("value") or 0) / (10000 * (rich or wealth()))


def bid(value):
    """Предложение: на четверть выше оценки игры, не меньше +$1 000 (тысячами); оценка $0 → $0."""
    return int(max(round(value * 1.25, -3), value + 1000)) if value else 0


ASKS = HERE.parent / "data" / "wage_asks.json"


def remember_ask(uid, name, want):
    """Сколько просил игрок, не поместившийся под потолок: {uid: {name, want, date}} (29.06.2006: Клочкова за $525 позвали снова при $369)."""
    if not want:
        return
    d = json.load(open(ASKS, encoding="utf-8")) if ASKS.exists() else {}
    row = {"name": name, "want": want, "date": R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))}
    try:                                              # уровень и известность — чтобы учиться предсказывать запрос (wage_guess.py)
        import wage_guess as G
        row["ca"], row["rep"] = G.features(SC.by_uid(uid))
    except Exception:
        pass
    d[str(uid)] = row
    __import__("safe_json").dump(d, ASKS)


def too_dear(uid, room):
    """Просил за последние 120 дней больше, чем сейчас свободно; не просил — по оценке (с запасом на её ошибку в 1,4 раза)."""
    pv = SC.by_uid(uid)
    exact = __import__("wage_ask").ask(pv) if pv else None
    if exact:                                         # 28.07.2007: игра сама говорит, сколько он попросит
        return exact > 1.04 * max(0, room)
    a = (json.load(open(ASKS, encoding="utf-8")) if ASKS.exists() else {}).get(str(uid))
    if a and 0 <= _days(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)), a["date"]) < 120:
        return a["want"] > room
    try:
        import wage_guess as G
        pv = SC.by_uid(uid)
        return bool(pv) and G.guess(pv) > 1.4 * max(0, room)
    except Exception:
        return False


def choose(n=MAX_BUYS):
    d = json.load(open(OUT, encoding="utf-8"))
    gd, sq = R.squad()
    by = {x["uid"]: x for x in d["list"]}
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    import datetime
    today = datetime.date.fromisoformat(gd)
    # 20.12.2026: отказ «потолок $0» (квотный белорус, ошибка deal_cap) — не повод ждать AGAIN
    # 21.12.2026: Козлов (квотный DC) — 14.01.2015 клуб просил $266 000 при потолке $139 000, отказались; через AGAIN (15.03) позвали
    # снова за $119 000 → снова $247 000, «отказываемся» — два сорванных. Запомненная цена клуба выше STRETCH × потолка — не зовём
    def asked_too_much(u):
        v = sent.get(str(u)) or {}
        ask = v.get("club_ask")
        if not ask:
            m = re.search(r"просят \$([\d,]+)", v.get("over") or "")
            ask = int(m[1].replace(",", "")) if m else 0
        if not ask:
            return False
        try:
            return ask > STRETCH * deal_cap(v)
        except Exception:
            return False
    old = lambda u: str(u) in sent and (0 <= (today - datetime.date.fromisoformat(sent[str(u)]["date"])).days < AGAIN
                                        and "потолок $0" not in (sent[str(u)].get("over") or "") or asked_too_much(u))
    room = open_room(sent)
    d["list"] = [x for x in d["list"] if not too_dear(x["uid"], room)]
    few = {x["uid"] for x in sorted(d["list"], key=lambda x: -worth(x, x["team_gain"] or 0))[:14] if not old(x["uid"])}     # 28 × 5 расчётов = 3 минуты
    # 20.12.2026: кандидаты под квоту белорусов (loans.find «quota») по пользе основе в 14 не попадали — добавляем 6 сильнейших
    try:                                              # 20.12.2026: в расчёт — сильнейшие квотные, кого можно оплатить
        qroom = QUOTA_BUDGET * max(0.0, budget_usd()[0] - pending_usd()) / real()
    except Exception:
        qroom = 0
    cheap = lambda x: (price(x["uid"]).get("value") or 0) <= qroom
    few |= {x["uid"] for x in sorted((x for x in d["list"] if x.get("quota") and not old(x["uid"]) and cheap(x)), key=lambda x: -(x.get("strength") or 0))[:6]}
    pool = L.players(few, gd)
    team, out = list(sq), []
    for _ in range(n):
        best = max(((worth(by[p["uid"]], g), g, p) for p in pool if (g := W.team_gain(team, p)) >= 0.5), key=lambda t: t[0], default=None)
        if not best or best[0] <= 0:
            break
        out.append((by[best[2]["uid"]], best[1]))
        team.append(best[2])
        pool.remove(best[2])
    # 18.12.2026 (пользователь): квота заявки на еврокубки — 8 подготовленных в Беларуси; у нас граждане Беларуси
    # только юниоры, и Auto Select отдал им 8 мест из 25. Не хватает сильных белорусов — берём сильнейших, кто проходит в наши 25 по
    # силе (планка — 25-й), даже если основу не усиливают
    try:
        # 22.12.2026 (Масло: куплен 04.01.2016 под квоту за $25 000 и $11 750 в месяц, через 13 дней — «разгрузка», 13.02 — увольнение с
        # выплатой $300 000, совет запретил): квота нужна только для заявки на еврокубок, а в 2016-м нас там нет (4-е место 2015, в календаре
        # только лига, кубок и товарищеские). Квотных берём, только когда в календаре есть еврокубковый турнир
        import squad_register as SQ
        if not SQ.europe_ahead():                     # 26.02.2010: чемпион в феврале уже знает, что летом отбор ЛЧ, — календаря не ждём
            raise LookupError("еврокубка впереди нет — квота не нужна")
        gap, bar = SQ.home_gap()[0], SQ.quota_bar()   # 20.12.2026 (пользователь): уровень ротации; вместо юниоров — чуть ниже
        import wage_guess as _G
        import transfer_list as _TL
        pay = lambda p: _G.guess(SC.by_uid(p["uid"])) <= QUOTA_WAGE * _TL.budget()[1]      # Масло 2016: запасной за $11 750 в месяц обошёлся в $300 тыс. выплаты
        strength = lambda p: max((p.get("scores_ca") or p["scores"]).values())
        # пользователь — не больше HOME_PER_WINDOW за окно, постепенно
        import datetime
        today = datetime.date.fromisoformat(gd)
        took = sum(1 for v in sent.values() if v.get("quota") and v.get("sent") and 0 <= (today - datetime.date.fromisoformat(v["date"])).days <= 90)
        # 20.12.2026: Цыгалко (клуб согласен, $188 000) держал бюджет, а Дащука звали следом — потолок упал до $58–86 тыс. → два отказа
        # и сорванные. Пока квотная сделка не закрыта (позвали ≤ 21 дня назад, без «over»), следующего белоруса не зовём
        open_q = any(v.get("quota") and v.get("sent") and not v.get("over") and 0 <= (today - datetime.date.fromisoformat(v["date"])).days <= 21
                     for v in sent.values())
        if open_q:
            took = HOME_PER_WINDOW
        room = max(0, min(gap, HOME_PER_WINDOW - took) - sum(1 for x, _ in out if x.get("nation") == R.HOME_NATION))
        # 20.12.2026: квотный набор брал сильнейших без оглядки на цену — Афанасьев $2,36 млн, Жук $1,96 млн при свободных $407 тыс. →
        # «план» не по карману, покупок 0. Только те, чья ставка помещается в QUOTA_BUDGET свободного бюджета
        try:
            qroom = QUOTA_BUDGET * max(0.0, budget_usd()[0] - pending_usd()) / real()
        except Exception:
            qroom = 0
        afford = lambda p: (by[p["uid"]].get("value") if by[p["uid"]].get("value") is not None else price(p["uid"]).get("value") or 0) <= qroom
        for p in sorted((p for p in pool if strength(p) >= bar and afford(p) and pay(p) and R.familiarity(p["position_raw"], "GK") < 0.7), key=strength, reverse=True)[:room]:
            fee = by[p["uid"]].get("value")
            ok, why = quota_pays(p, fee if fee is not None else price(p["uid"]).get("value") or 0)
            if not ok:
                __import__("fmapi").log({"type": "review", "text": f"Под квоту не зовём {p['name']}: не окупится", "detail": why})
                continue
            by[p["uid"]]["quota"] = True
            out.append((by[p["uid"]], round(max(0.0, W.team_gain(team, p)), 1)))
            team.append(p)
    except LookupError:
        pass
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Квота белорусов не посчитана", "detail": repr(e)[:150]})
    return out


def quota_pays(p, usd, wage=None):
    """Окупается ли белорус под квоту: прибавка еврозаявке в $ (пункт — как у потолка цены; Кубок УЕФА — треть от ЛЧ) против цены с двойной
    оплатой и зарплаты за год. 30.03.2011: Денисевич (MC 128, $106 тыс., клубу уйдёт $212 тыс.) прибавлял заявке 0,18 пункта ≈ $9 тыс. →
    (да/нет, пояснение)"""
    import squad_register as SQ
    import export_state as E
    import wage_guess as G
    g = SQ.quota_gain(p)
    if g is None:
        return False, "прибавка заявке не посчитана"
    champion = M.mem(M.u32(M.u32(E.find_club("FC Baranovichi") + 0x68)) + 0x60, 1)[0] == 1
    good = max(0.0, g) * CL_PRIZE_USD * CL_CHANCE_PER_GOAL * GOALS_PER_POINT * (1 if champion else 1 / 3)
    cost = usd * real() + 12 * (wage if wage is not None else G.guess(SC.by_uid(p["uid"])) or 0)
    return good >= cost, f"еврозаявка +{g}, это ≈${good:,.0f}; цена и зарплата за год ${cost:,.0f}"


def quota_regret(head):
    """Письмо «X set to sign»: белорус под квоту, который не окупается, → (имя, почему) или None."""
    import datetime
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    for u, v in sent.items():
        if v.get("quota") and v.get("sent") and not v.get("over") and about(v["name"], head) \
                and 0 <= (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(v["date"])).days <= 60:
            ok, why = quota_pays(L.players({int(u)}, gd)[0], v.get("agreed_usd") or v.get("usd") or 0, (v.get("contract") or {}).get("want"))
            if not ok:
                v["over"] = f"отменили сами: {why}"
                save_sent(sent)
                return v["name"], why
    return None


def buy(uid, usd, send=False, why="", up_to=None, gain=0.0):
    """Предложение клубу: Transfer, сумма usd. → {sent|error, line}."""
    import fmapi
    import fmui as U
    import transfer_offer as T
    if send:
        # 21.12.2026 (сорванные 02–05.12.2015: Жук — $706 000, Культышев — $28 000 за вратаря 152/183, клубы отказали без встречной):
        # проверка цены клуба была только в T.approach, а покупка талантов (choose → buy) и keep_loans шли мимо. Теперь здесь — для
        # всех путей: ставка не ниже ACCEPT·цены клуба; если это выше up_to (или STRETCH × нашей суммы, если потолок не передан)
        # или бюджета — не зовём
        want = club_price_usd(uid)
        if want:
            need = round(ACCEPT * want / 1000 + 0.5) * 1000
            top = up_to or round(STRETCH * usd)
            if need > top or not allow(need, gain):
                fmapi.log({"type": "review", "text": f"Не зовём uid {uid}: клуб хочет ~${want:,}",
                           "detail": f"наша сумма ${usd:,}, предел ${top:,} — ставку отклонили бы (цена клуба 0x98F4D0); {why[:120]}"})
                return {"error": f"клуб хочет ${want:,}, предел ${top:,}", "skipped": True}
            usd = max(usd, need)
    U.open_person(uid)
    time.sleep(0.3)
    try:
        if not U.person_action("Make An Offer"):
            return {"error": "Make An Offer отклонено"}
    except LookupError:                                # 24.01: наше предложение уже в работе — пункта в меню нет
        return {"error": "предложение уже в работе"}
    U.wait(lambda: T._screen() and T.texts(), 5, settle=0.3)
    o = T._screen()
    if not o:
        said = __import__("info_box").close()
        return {"error": said or f"экран предложения не открылся: {U.screen_root()[0]}"}
    to_transfer()
    if usd:
        M.get("/call", fn=hex(T.HANDLER), this=hex(o), args=f"{int.from_bytes(b'chch', 'big'):#x},{U.make_pvl({'valu': round(usd / 1.9)}):#x}")
        near = lambda: (m := re.search(r"value of transfer is (?:in excess of )?\$([\d,]+)", " ".join(T.texts()))) and abs(int(m[1].replace(",", "")) - usd) <= max(1000, 0.2 * usd)
        U.wait(near, 3, settle=0.1)
    tx = " ".join(T.texts())
    m = re.search(r"value of transfer is (?:in excess of )?\$([\d,]+)", tx)
    shown = int(m[1].replace(",", "")) if m else 0
    res = {"usd": usd, "shown": shown, "sent": False, "budget": (re.search(r"transfer budget of \$([\d,.KM-]+)", tx) or [0, None])[1]}
    # 18.12.2026 (пользователь): после отмены
    # переговоров с процентом игра сама ставит на экран чистую сумму, на которую клуб согласен (Смирновс: $140 000 вместо $72 000 + 50 %).
    # Если она в пределах нашего потолка up_to — соглашаемся на неё, а не считаем ошибкой
    if up_to and usd < shown <= up_to and M.mem(o + T.MODE_OFF, 1)[0] == 1:
        fmapi.log({"type": "decision", "text": f"Покупка: доплачиваем до ${shown:,} без процента от продажи", "detail": f"хотели ${usd:,}, потолок ${up_to:,}"})
        usd = res["usd"] = shown
    if abs(shown - usd) > max(1000, 0.2 * usd) or M.mem(o + T.MODE_OFF, 1)[0] != 1:
        return {**res, "error": f"сумма или тип не встали (на экране ${shown:,}, тип {M.mem(o + T.MODE_OFF, 1)[0]})"}
    if not send:
        return res
    if not U.confirm_screen("TRANSFER_OFFER_SCREEN", "Make Offer" if U.modal_menu_of("Make Offer") else "Make New Offer"):
        return {**res, "error": "Make Offer не принят"}
    U.wait(lambda: "TRANSFER_REASON_DIALOG" in U.current_dialogs(), 5, settle=0.3)
    yes = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Yes"]
    if U.screen_root()[0] != "TRANSFER_REASON_DIALOG" or len(yes) != 1:
        return {**res, "error": f"окна подтверждения нет: {U.screen_root()[0]} {U.current_dialogs()}"}
    U.press_addr(yes[0]["addr"], "Предложение о покупке: Yes")
    U.wait(lambda: not U.current_dialogs(), 5, settle=0.3)
    if U.current_dialogs():
        return {**res, "error": f"окно осталось: {U.current_dialogs()}"}
    fmapi.log({"type": "decision", "text": why, "detail": f"предложено ${usd:,}, игра оценивает в ${shown:,}"})
    return {**res, "sent": True}


def run(send=True):
    import datetime
    gd = find()["date"]
    # 21.06.2006: договариваемся заранее, с начала поиска, — игрок придёт, когда откроется окно; в последнюю неделю цена растёт впятеро (Володько, апрель)
    if not __import__("search_window").is_open(datetime.date.fromisoformat(gd)):
        return []
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    plan = choose()
    for x, _ in plan:
        if x.get("value") is None:
            x.update(price(x["uid"]))
    bids = [(x, g, bid(x["value"])) for x, g in plan if not x.get("error") and x.get("value") is not None]      # цена не прочитана — не предлагаем
    # 20.12.2026: Тигорев — клуб согласился, а запрос зарплаты выше предела совета → отзыв, сорванное. Прогноз wage_ask (±1 %) против
    # board_cap — до ставки, как в approach
    lim = board_cap()
    if lim:
        try:
            import scout as SC
            import wage_ask
            keep = []
            for t in bids:
                w = wage_ask.ask(SC.by_uid(t[0]["uid"]))
                lim = board_cap(uid=t[0]["uid"])
                if w and w > lim:
                    __import__("fmapi").log({"type": "review", "text": f"Не зовём {t[0]['name']}: попросит ~${w:,} в месяц, совет разрешает до ${lim:,}"})
                else:
                    keep.append(t)
            bids = keep
        except Exception:
            pass
    print("план:", [(x["name"], x["ca"], x["age"], x["role"], f"+{g}", f"${b}") for x, g, b in bids])
    if not send or not bids:
        return []
    if not allow(sum(b for _, _, b in bids)):         # 03.04.2006: пятеро за $23 тыс. не по карману → отказывались от всех; берём по порядку, пока хватает
        good, total = [], 0
        for t in bids:
            if t[2] == 0 or allow(total + t[2]):
                good.append(t)
                total += t[2]
        bids = good
    done = []
    for x, g, b in bids:
        if not fits(x["uid"], sent, x["name"]):
            continue
        r = buy(x["uid"], b, send=True, why=f"Покупка: {x['role']} {x['name']} ({x['age']}, {x['club']}) — уровень {x['ca']}, потолок {x['pa']}, основа +{g}, ${b:,}")
        print(x["name"], r)
        if r.get("skipped"):                          # 21.12.2026: цена клуба выше предела — не ставка; помним, чтобы не звать каждый день
            sent[str(x["uid"])] = {"name": x["name"], "date": gd, "usd": 0, "gain": g, "sent": False, "error": r.get("error"), "club_ask": True}
            save_sent(sent)
            continue
        sent[str(x["uid"])] = {"name": x["name"], "date": gd, "usd": b, "gain": g, "sent": r.get("sent"), "error": r.get("error"), **({"quota": True} if x.get("quota") else {})}
        save_sent(sent)
        if r.get("sent"):
            done.append(x["name"])
    return done


DONE = HERE.parent / "data" / "transfers_letters.json"
PRE_STRETCH = 1.1          # 23.12.2026: до ставки — до 1,1 потолка (allow проверяет деньги)
STRETCH = 1.3              # 19.12.2026: просят до 1,3 нашего потолка — соглашаемся, не отменяем
QUOTA_WAGE = 0.025            # запасному под квоту — не больше такой доли фонда зарплат
HOME_PER_WINDOW = 3          # 20.12.2026 (пользователь); было 2 ()
PER_GAIN = 4000              # $ за пункт прироста основы — потолок торга (Брешченко +3,0 → до $12 000; Янущ +1,1 → $4 400, а просят $51 000)


def about(name, tx):
    """Письмо об этом игроке? По фамилии, а если игра зовёт коротко — по имени в самом письме: 13.02.2008 «…to discuss a contract with Victor» — это
    Victor Simões de Oliveira, 127; письмо осталось без ответа и остановило прогон."""
    tx = tx or ""
    if re.search(r"\b" + re.escape(name.split()[-1]) + r"\b", tx):
        return True
    m = re.search(r"(?:discuss a contract with|deal worth [^.]*? for|negotiation over) ([^.,]+?)\s*(?:\.|,|$|  )", tx)
    return bool(m) and set(m[1].split()) <= set(name.split())


UNANSWERED = 0xFFFE       # письмо о покупке, +0x20 (младшее слово): ответа ещё нет


def unanswered(addr):
    return M.u32(addr + 0x20) & 0xFFFF == UNANSWERED


def letters():
    """Письма о наших покупках: [(адрес, класс, номер новости, текст)] — свежие (до 12 дней), ещё не разобранные."""
    import datetime
    import advance as A
    import export_state as E
    import fmui as U
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    seen = set(json.load(open(DONE, encoding="utf-8"))) if DONE.exists() else set()
    out = []
    for cls in ("TRANSFER_OFFER_CONTRACT_NEWS", "TRANSFER_NEGOTIATION_NEWS"):
        for o in M.objects(cls)[0]:
            d = E.fm_date_to_iso(M.u32(o + 0x14))
            num = M.u32(o + 0x1C)
            if not d or not 0 <= (today - datetime.date.fromisoformat(d)).days <= 12 or f"{d}:{num}" in {x[2] for x in out}:
                continue
            # 27.06.2013, Окечукву: письмо открылось с текстом прежнего («клуб принял предложение»), его записали разобранным, и игра стояла 10 минут.
            # Сегодняшнее письмо без ответа держит дату → разбираем, даже если оно уже «разобрано»
            if f"{d}:{num}" in seen and not (d == str(today) and cls == "TRANSFER_OFFER_CONTRACT_NEWS" and unanswered(o)):
                continue
            out.append([o, cls, f"{d}:{num}", None])
    for x in out:
        if U.screen_root()[0] != "NEWS_SCREEN":
            nb = [b for b in U.buttons(["ACTION_BUTTON"]) if any(p.get("evid") == "NEWS" for _, p in U.action_fields(b["addr"], span=0xF0))]
            if not nb:
                return []
            U.press_addr(nb[0]["addr"], None, "Входящие")
            time.sleep(2)
        M.get("/call", fn=hex(A.OPEN_NEWS), this=hex(U.screen_root()[1]), args=f"{x[0]:#x},1")
        time.sleep(1.5)
        for _ in range(8):
            x[3] = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if len(t[3]) > 30)
            if x[1] != "TRANSFER_OFFER_CONTRACT_NEWS" or not unanswered(x[0]) or "permission to discuss a contract" in x[3]:
                break
            time.sleep(0.5)                           # на экране ещё прежнее письмо
    return out, seen


def accept_demands(usd, why):
    """Открыт экран встречного предложения клуба (Respond): сумма не выше usd → «Accept Demands» → Yes."""
    import fmapi
    import fmui as U
    import transfer_offer as T
    for _ in range(8):
        time.sleep(0.4)
        if T._screen():
            break
    else:
        return {"error": f"экран ответа не открылся: {U.screen_root()[0]}"}
    tx = " ".join(T.texts())
    m = re.search(r"value of transfer is (?:in excess of )?\$([\d,]+)", tx)
    shown = int(m[1].replace(",", "")) if m else None
    if shown is None or shown > usd:
        return {"error": f"на экране ${shown}, ждали до ${usd}"}
    sell_on = re.search(r"(\d+)% of (?:the )?next sale", tx)      # 18.12.2026, пользователь
    if sell_on and int(sell_on[1]) > 0:                             # — такие условия не принимаем, зовём чистой суммой
        return {"error": f"просят {sell_on[1]}% от следующей продажи", "sell_on": int(sell_on[1]), "shown": shown}
    if not U.modal_menu_of("Accept Demands") or not U.confirm_screen("TRANSFER_OFFER_SCREEN", "Accept Demands"):
        return {"error": "Accept Demands недоступен"}
    time.sleep(2)
    yes = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Yes"]
    if len(yes) == 1:
        U.press_addr(yes[0]["addr"], "Условия клуба: Yes")
        time.sleep(2)
    if U.current_dialogs():
        return {"error": f"окно осталось: {U.current_dialogs()}"}
    fmapi.log({"type": "decision", "text": why, "detail": f"условия клуба приняты, ${shown:,}"})
    return {"sent": True, "usd": shown}


def plain_offer(uid, v, ask, cap, pct):
    """Клуб согласен, но с процентом от следующей продажи: отменяем эти переговоры и сразу зовём заново чистой суммой
    (наши предложения процента не содержат) — на 10 % выше просимого, но не выше потолка."""
    import fmapi
    import fmui as U
    # 19.12.2026 (пользователь):
    # процент переводим в чистую сумму: ask / (1 − процент) — 35% → ×1,54, 50% → ×2. Не выше STRETCH × потолка
    usd = min(int(STRETCH * cap), int(round(ask / max(0.1, 1 - pct / 100), -3)))
    try:
        U.confirm_screen("TRANSFER_OFFER_SCREEN", "Cancel Offer")
        time.sleep(1.5)
        yes = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Yes"]
        if U.current_dialogs() and len(yes) == 1:
            U.press_addr(yes[0]["addr"], None, "Отмена переговоров: Yes")
            time.sleep(1.5)
    except Exception as e:
        return {"error": f"отменить переговоры не вышло: {e}"[:150]}
    v["plain_tried"] = True
    v["plain_usd"] = usd
    v["plain_cap"] = cap
    v["plain_at"] = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    for attempt in range(2):                          # 09.03.2010: сразу после отмены экран старых переговоров ещё открыт — «сумма не встала»
        try:
            U.open_menu_link("Manager", "Baranovichi Tactics")
        except Exception:
            pass
        time.sleep(1.5)
        r = approach({"uid": uid, "name": v["name"], "free": False, "role": v.get("role")}, usd, True,
                     f"Покупка: {v['name']} — без {pct}% от следующей продажи, предлагаем ${usd:,} чистыми", max_wage=v.get("max_wage") or 1500, up_to=cap)
        if r.get("sent"):
            break
    fmapi.log({"type": "decision" if r.get("sent") else "alert", "text": f"Покупка: {v['name']} — клуб хотел {pct}% от следующей продажи",
               "detail": f"отменили, позвали заново за ${usd:,} без процента (просили ${ask:,}, потолок ${cap:,}); {r.get('error') or 'ушло'}"})
    return {**r, "plain": True}


def finish_deal(item, why, detail):
    """Пункт бокового меню экрана предложения («Cancel Offer», «Accept Demands») → Yes."""
    import fmapi
    import fmui as U
    if not U.modal_menu_of(item) or not U.confirm_screen("TRANSFER_OFFER_SCREEN", item):
        return False
    time.sleep(2)
    yes = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Yes"]
    if len(yes) == 1:
        U.press_addr(yes[0]["addr"], f"{item}: Yes")
        time.sleep(2)
    fmapi.log({"type": "decision", "text": why, "detail": detail})
    return not U.current_dialogs()


def counter_open():
    """27.01: открыт экран встречного предложения НАМ (мы покупаем) — решить сразу: по карману и стоит того → «Accept Demands», иначе «Cancel Offer».
    Раньше offers.handle пропускал его, письмо оставалось без ответа, и прогон ходил по кругу. → True, если это наша покупка и ответ дан."""
    import transfer_offer as T
    import fmui as U
    if not T._screen() or not U.modal_menu_of("Accept Demands"):
        return False
    tx = " ".join(T.texts())
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    who = next(((u, v) for u, v in sent.items() if v["name"] in tx or " ".join(reversed(v["name"].split())) in tx), None)
    m = re.search(r"value of transfer is (?:in excess of )?\$([\d,]+)", tx)
    ask = int(m[1].replace(",", "")) if m else None
    if not who:
        # 19.12.2026: Концедалов (Сатурн, 06.07.2012) — встречное предложение по игроку, которого нет в нашем списке; откуда ставка,
        # по 150 знакам не понять → пишем экран целиком и что лежит в списке
        # 07.03.2009: «Lokomotiv Minsk's Yuriy Zhiltsov is currently listed for loan» — клуб сам предложил своего; это не сорванная наша ставка
        m = re.search(r"'s ([^.]{3,40}?) is currently listed for (loan|transfer)", tx)
        if m:
            return finish_deal("Cancel Offer", f"Нам предложили {m[1]} ({'аренда' if m[2] == 'loan' else 'продажа'}) — не звали, не берём", tx[:300])
        return finish_deal("Cancel Offer", "Покупка: неизвестное предложение отменено", tx[:900] + f" | в списке: {[v.get('name') for v in sent.values()][-12:]}")
    u, v = who
    cap = deal_cap(v)
    sell_on = re.search(r"(\d+)% of (?:the )?next sale", tx)
    if ask is not None and sell_on and int(sell_on[1]) > 0 and not v.get("plain_tried"):
        # 19.12.2026 (пользователь): здесь условия клуба принимались
        # целиком, с процентом (Аделейе, 18.02.2012). Процент не берём — зовём заново чистой суммой
        r = plain_offer(int(u), v, ask, cap, int(sell_on[1]))
        v.update(usd=r.get("usd") or v.get("usd"), sent=r.get("sent"), error=r.get("error"))
        save_sent(sent)
        return True
    if ask is not None and ask <= cap and allow(ask, going=True):
        ok = finish_deal("Accept Demands", f"Покупка: {v['name']} — соглашаемся на ${ask:,}", f"потолок ${cap:,}")
        v.update(usd=ask, accepted=ok)
    else:
        ok = finish_deal("Cancel Offer", f"Покупка: {v['name']} — отказываемся", f"просят ${ask or 0:,}, потолок ${cap:,}")
        v["over"] = f"просят ${ask or 0:,}, потолок ${cap:,}"
        if ask:
            v["club_ask"] = ask                        # 21.12.2026: без этого через AGAIN звали снова за ту же цену (Козлов)
    save_sent(sent)
    return ok


def open_letter(addr):
    import advance as A
    import fmui as U
    if U.screen_root()[0] != "NEWS_SCREEN":
        nb = [b for b in U.buttons(["ACTION_BUTTON"]) if any(p.get("evid") == "NEWS" for _, p in U.action_fields(b["addr"], span=0xF0))]
        U.press_addr(nb[0]["addr"], None, "Входящие")
        time.sleep(2)
    M.get("/call", fn=hex(A.OPEN_NEWS), this=hex(U.screen_root()[1]), args=f"{addr:#x},1")
    time.sleep(1.5)


def contract_from_letter(addr, uid, why, max_wage=None, push=False):
    """Клуб разрешил говорить с игроком → кнопка письма «Offer Contract» (через профиль письмо остаётся без ответа и держит Continue — 26.01)."""
    import contracts as C
    import fmui as U
    import signing as S
    open_letter(addr)
    b = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Offer Contract"]
    if not b:
        return {"error": "в письме нет «Offer Contract»"}
    U.press_addr(b[0]["addr"], None, why + ": Offer Contract")
    for _ in range(12):
        time.sleep(0.5)
        if U.screen_root()[0] == "CONTRACT_OFFER_SCREEN":
            break
    else:
        return {"error": f"окно контракта не открылось: {U.screen_root()[0]}"}
    S.window[0] = U.screen_root()
    time.sleep(0.8)
    years = C.term(C.age_of(uid), uid=uid)
    try:                                              # 20.12.2026: Умаров и Суприянто (23) отказывали с причиной «срок контракта» при 4,5 года —
        rec = (json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}).get(str(uid)) or {}      # повтор — на 2,5 года
        if rec.get("len_refused"):
            years = liked_term(C.age_of(uid), years)
            why += f" (срок {years} — прошлый отказ по сроку)"
    except Exception:
        pass
    return C.offer_full_time(uid, years=years, why=why, good=True, opened=True, max_wage=max_wage, push=push)


def _uid_of(person):
    """Номер игрока (строкой, как в transfers_sent.json) по указателю на персону из письма: запись игрока = персона − 0xD4."""
    b = M.try_mem(person - 0xD4 + 0xEC, 4)
    return str(struct.unpack("<i", b)[0]) if b else None


def wage_now(uid, v):
    """Потолок зарплаты новичка на сегодня. 24.12.2026: Костича звали в феврале 2014-го с потолком и прибавкой августа 2012-го ($38 114, +1,8), а последний
    поиск (data/market.json) даёт +2,8. Нет в поиске — по записи о сделке."""
    old = v.get("max_wage")
    if not v.get("market") or not v.get("team_gain"):
        return old
    try:
        import market as K
        book = json.load(open(HERE.parent / "data" / "market.json", encoding="utf-8"))
        x = next((x for x in book["list"] if str(x["uid"]) == str(uid)), None)
        if not x:
            return old
        return round(max(old or 0, K.wage_cap({**x, "usd": max(x.get("usd") or 0, v.get("usd") or 0)})))
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": f"Потолок зарплаты не пересчитан: {v.get('name')}", "detail": repr(e)[:150]})
        return old


def bargain(letter, top):
    """Ответ игрока на наш контракт с торгом (окно staff_hire.counter): чей он → (uid, запись, потолок с допуском) или None."""
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    for u, v in sent.items():
        if v.get("sent") and v.get("name") and (v["name"] in (letter or "") or v["name"] in (top or "")) and (v.get("contract") or {}).get("want"):
            cap = wage_now(u, v)
            return u, v, round(cap * __import__("contracts").DEAL_ASK) if cap else None
    return None


SHORT_TERM = 2.5         # 20.12.2026: срок при повторе после отказа «срок контракта»
LONG_REP = 0x109A        # 0x9B52D0: ниже этой репутации клуба (4 250) игрок старше 21 не хочет срока длиннее 1,5 года


def liked_term(age, years):
    """Срок для повтора. 14.01.2012: Атуи (25, 170/189, $27 тыс., просил $8 тыс.) отказал только из-за срока: предложили 3,5 года. Код игры (0x9B52D0, штраф —
    квадрат разницы в месяцах): клуб с репутацией ниже LONG_REP, игроку 22+ — желанный срок 1,5 года. Продлим потом, пока согласен."""
    import export_state as E
    rep = struct.unpack("<h", M.mem(M.u32(M.u32(E.find_club("FC Baranovichi") + 0x68)) + 0x6C, 2))[0]
    if (age or 30) >= 22 and rep < LONG_REP and years > 1.5:
        return 1.5
    return SHORT_TERM if years > SHORT_TERM else min(4.5, years + 1)

REASONS = {1: "роль в команде", 2: "мала зарплата (wage)", 4: "мало значения для команды", 8: "срок контракта", 0x10: "премия за выход (bonus)", 0x20: "премия за гол (bonus)",
           0x40: "премия (bonus)", 0x80: "премия за победу (bonus)", 0x100: "разовая выплата (bonus)", 0x200: "тип контракта", 0x4000: "хочет частичный контракт"}


def decisions():
    """Письма «X has rejected the contract offer»: записать причину; если дело в зарплате — один раз повторить (offer_full_time теперь считает полный контракт)."""
    import datetime
    import advance as A
    import export_state as E
    import fmapi
    import fmui as U
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    wait = {u: v for u, v in sent.items() if v.get("sent") and not v.get("over") and (v.get("contract") or {}).get("want")}
    if not wait:
        return []
    gd = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    today = datetime.date.fromisoformat(gd)
    out = []
    for o in M.objects("TRANSFER_CONTRACT_DECISION_NEWS")[0]:
        d = E.fm_date_to_iso(M.u32(o + 0x14))
        if not d or not 0 <= (today - datetime.date.fromisoformat(d)).days <= 45:
            continue
        # 13.08.2007: письмо об отказе Мехии открылось, а текст был ещё прежний → ответ потерян, место в зарплатах занято до сентября.
        # Кто и что ответил — из памяти письма (+0x24 персона, +0x3C: 2 согласен, 3 отказ), текст нужен только ради причины
        u = _uid_of(M.u32(o + 0x24))
        v, verdict = wait.get(u), M.mem(o + 0x3C, 1)[0]
        if not v or v.get("over") or v.get("agreed") or d < v["date"]:
            continue
        if verdict == 3:
            # 12.05.2007 (пользователь): причина — маска судьи 0xBD4B80 в письме, +0x64 (Талль: 0x10 — премия за выход,
            # как и на экране); раньше открывали письмо и ждали текст до 4 с
            mask = M.u32(o + 0x64)
            why = ", ".join(t for k, t in REASONS.items() if mask & k) or f"причина {mask:#x}"
            bonus = bool(mask & 0x1F0)                             # 01.04.2007 (Талль): премии теперь подбираем — есть смысл повторить
            money = bool(mask & 2) or bonus
            again = money and v.get("money_tries", 1 if v.get("retried") else 0) < 2      # 20.12.2026: два повтора (первый давал ту же сумму)
            again = again or bool(mask & 8) and not v.get("len_refused")      # 14.01.2012 (Атуи): отказ только из-за срока не повторяли вовсе
            v.update(over="отказ игрока: " + why[:120], retry=again, bonus=bonus, len_refused=bool(mask & 8))
            unpromise(u)
            out.append(v["name"])
            fmapi.log({"type": "review", "text": f"Отказ: {v['name']}" + (" — повторим " + ("с большей зарплатой" if money else "с другим сроком") if again else ""), "detail": f"{why[:200]}; предлагали ${(v.get('contract') or {}).get('want')}"})
        elif verdict == 2:
            v["agreed"] = d
    save_sent(sent)
    return out


PRICE_AGAIN, PRICE_WAITS = 5, 8                 # дней между проверками цены клуба и сколько раз проверяем


def retry(n=2):
    """Повторить предложение тем, кто отказался из-за денег: клубу — прежняя сумма, игроку — полная цена полного контракта."""
    import datetime
    import export_state as E
    import search_window
    gd = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    out = []
    for u, v in sent.items():
        if not v.get("retried") and not v.get("retry") and "prefer a substantial bonus" in (v.get("over") or "") and (gd - datetime.date.fromisoformat(v["date"])).days < 30:
            v.update(retry=True, bonus=True)              # отказы из-за премий до этого правила — тоже один раз повторить
        if "срок контракта" in (v.get("over") or "") and "len_refused" not in v:
            v["len_refused"] = True                       # 20.12.2026: отказы по сроку до правки
        only_len = v.get("len_refused") and str(v.get("over") or "").endswith("отказ игрока: срок контракта")
        if only_len and v.get("retried") and not v.get("fit") and (gd - datetime.date.fromisoformat(v["date"])).days < 45:
            v.update(retry=True, retried=False, fit=True)     # 11.08.2012, Костич: оба срока были наугад; теперь по желанной дате (contracts.fit_years) — ещё раз
        if only_len and not v.get("retry") and not v.get("retried") and (gd - datetime.date.fromisoformat(v["date"])).days < 45:
            v["retry"] = True
        if v.get("retried") and not v.get("last_want") and "мала зарплата" in (v.get("over") or "") and (gd - datetime.date.fromisoformat(v["date"])).days < 60:
            # 20.12.2026: повторы до правки давали ту же сумму (Суприянто $3 625 трижды: прошлое предложение стиралось — contract=None) — ещё раз
            v.update(retry=True, money_tries=1, last_want=(v.get("contract") or {}).get("want"))
        if str(v.get("over") or "").startswith("повтор не ушёл: клуб хочет") and "price_waits" not in v and (gd - datetime.date.fromisoformat(v["date"])).days < 45:
            v.update(retry=True, retried=False, price_waits=0, next_try=str(gd + datetime.timedelta(days=PRICE_AGAIN)))      # брошенные до этого правила
        if len(out) >= n or not v.get("retry") or str(gd) < (v.get("next_try") or ""):
            continue
        if not search_window.is_open(gd):                 # окно закрыто — повторим, когда откроется следующее
            continue
        if v["usd"] and not allow(v["usd"]):
            continue
        try:                                              # 11.08.2012, Костич: +5 865 до первого предложения, −13 664 после двух отказов — третье он бы и не слушал
            import scout
            import staff_interest
            import willing
            mark = staff_interest.player_interest([scout.by_uid(int(u))])[0]
            if mark is not None and mark < willing.MIN_INTEREST:
                v["next_try"] = str(gd + datetime.timedelta(days=PRICE_AGAIN))
                __import__("fmapi").log({"type": "review", "text": f"Повтор отложен: {v['name']} сейчас не хочет к нам", "detail": f"интерес {mark} при пороге {willing.MIN_INTEREST}; спросим {v['next_try']}"})
                continue
        except (LookupError, TypeError):
            pass
        if v.get("bonus") or only_len:                    # дело не в зарплате — её не поднимаем
            __import__("contracts").NOT_WAGE[u] = True
        why = f"Ещё раз: {v['name']} — отказался от ${(v.get('contract') or {}).get('want')} в месяц, предложим " + ("другой срок" if only_len else "больше")
        if v.get("free"):                                 # 04.02.2012: у свободного нет клуба — «Make An Offer» не откроется, зовём сразу контрактом
            import contracts as C
            yrs = C.term(C.age_of(int(u)), uid=int(u))
            try:
                o = C.offer_full_time(int(u), years=liked_term(C.age_of(int(u)), yrs) if only_len else yrs, why=why, good=True, max_wage=v.get("max_wage") or 1500)
            except Exception as e:
                o = {"error": f"{type(e).__name__}: {e}"[:150]}
            r = {"sent": not o.get("error") and not (o.get("sent") or {}).get("error"), "error": o.get("error")}
        else:
            # 08.08.2012, Костич (DC 167/183, основа +1,8): первый раз клуб отдавал даром, к повтору захотел $301 тыс., а пределом стояла прежняя
            # сумма — $0. Предел — сколько игрок стоит нам (как при первой покупке), прежняя сумма — только нижняя граница
            cap = max(v.get("fee_cap") or 0, deal_price_cap(v) if v.get("team_gain") else 0, round(STRETCH * v["usd"]))
            r = buy(int(u), v["usd"], send=True, why=why, up_to=cap or None, gain=v.get("team_gain") or 0.0)
        v.update(retry=False, retried=True, money_tries=v.get("money_tries", 0) + 1)
        if r.get("sent"):
            v.pop("over", None)
            v["usd"] = r.get("usd") or v["usd"]
            v.update(sent=True, date=E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), contract=None, tries=0,
                     last_want=max((v.get("contract") or {}).get("want") or 0, v.get("last_want") or 0) or None)
            out.append(v["name"])
        elif str(r.get("error") or "").startswith("клуб хочет") and v.get("price_waits", 0) < PRICE_WAITS:
            # 29.02.2012: Ванча (19, 109/172) отказался от $2 650, а клуб за три дня поднял цену с $88 тыс. до $496 тыс. — на том и бросали.
            # Цена может вернуться: до закрытия окна спрашиваем снова через PRICE_AGAIN дней (ставка уйдёт только по прежнему пределу)
            v.update(retry=True, retried=False, money_tries=max(0, v.get("money_tries", 1) - 1), price_waits=v.get("price_waits", 0) + 1,
                     next_try=str(gd + datetime.timedelta(days=PRICE_AGAIN)), over=f"ждём, что цена вернётся: {r.get('error')}",
                     last_want=max((v.get("contract") or {}).get("want") or 0, v.get("last_want") or 0) or None)
        else:
            v["over"] = f"повтор не ушёл: {r.get('error')}"
    save_sent(sent)
    return out


def withdraw(addr):
    """Отказаться от игрока: письмо → Offer Contract → «Withdraw Offer» (пункт бокового меню окна контракта)."""
    import fmui as U
    open_letter(addr)
    b = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Offer Contract"]
    if b:
        U.press_addr(b[0]["addr"], None, "Отзываем предложение")
        for _ in range(12):
            time.sleep(0.5)
            if U.screen_root()[0] == "CONTRACT_OFFER_SCREEN":
                break
    if U.screen_root()[0] != "CONTRACT_OFFER_SCREEN":
        return False
    time.sleep(0.8)
    ok = U.confirm_screen("CONTRACT_OFFER_SCREEN", "Withdraw Offer")
    time.sleep(1.5)
    yes = [x for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") == "Yes"]
    if U.current_dialogs() and len(yes) == 1:
        U.press_addr(yes[0]["addr"], None, "Withdraw Offer: Yes")
        time.sleep(1)
    return bool(ok) and not U.current_dialogs()


PAY = {"team": 1300, "prospect": 1000}      # $ в месяц: сколько обычно просит новичок основы / на вырост (Сичяк 1300, Бреве 1300, Чазика 1065)


def rejected():
    """Отказы клубов прямо из памяти: TRANSFER_OFFER_REJECTED_NEWS +0x24 — персона (игрок + 0xD4), +0x14 — дата. Обещанные деньги и место
    под потолком освобождаются сразу, а не через 12 дней (03.04.2006: отказ по Михалёву держал $150). → [имя]."""
    import datetime
    import export_state as E
    import fmapi
    out, who = [], {}
    for o in M.objects("TRANSFER_OFFER_REJECTED_NEWS")[0]:
        try:
            uid = struct.unpack("<i", M.mem(M.u32(o + 0x24) - 0xD4 + 0xEC, 4))[0]
            who[str(uid)] = max(who.get(str(uid), ""), E.fm_date_to_iso(M.u32(o + 0x14)) or "")
        except Exception:
            continue
    loans = []
    # 10.06.2009: «Ведрич» не дал нашу встречную цену за Иванова — это письмо о НАШЕМ игроке, а старая запись о его покупке (март 2008)
    # становилась «клуб отказал» и считалась сорванной заявкой. Кто уже у нас — тех покупка закончена
    ours = {str(struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0]) for p in R.squad(mode="fast", reserves=True)[1]}
    for name in ("loans_sent.json", "transfers_sent.json"):
        path = HERE.parent / "data" / name
        sent = json.load(open(path, encoding="utf-8")) if path.exists() else {}
        new = [u for u, v in sent.items() if v.get("sent") and not v.get("over") and who.get(u, "") >= v["date"]
               and (datetime.date.fromisoformat(who[u]) - datetime.date.fromisoformat(v["date"])).days <= REPLY_DAYS      # Мирный: куплен 30.03.2009, продан 25.07.2010 — «клуб отказал»
               and not (name == "transfers_sent.json" and u in ours)]
        for u in new:
            sent[u].update(sent=False, over="клуб отказал " + who[u])
            # 22.12.2026: отказ взять НАШЕГО игрока в аренду (Яночкин, 14.07.2016) — не сорванная покупка; пишем отдельно
            (loans if name == "loans_sent.json" else out).append(sent[u]["name"])
        if new:
            __import__("safe_json").dump(sent, path)
    if out:
        fmapi.log({"type": "review", "text": "Клубы отказали: " + ", ".join(out), "detail": "место под потолком зарплат свободно"})
    if loans:
        fmapi.log({"type": "review", "text": "Аренда: клубы не взяли " + ", ".join(loans), "detail": "предлагали наших в аренду — не сорванная покупка"})
    return out + loans


def pay(kind):
    """Сколько места держать под новичка: у небогатого клуба — доля его потолка."""
    import transfer_list as TL
    return TL.scaled(PAY[kind], 0.03)                 # 03.04.2006: сколько попросит, узнаем из окна; за потолок не выпустит contracts.over_cap


OFFERS, OFFER_DAYS = Path(__file__).resolve().parent.parent / "data" / "offers_out.json", 14


def unpromise(uid):
    """Обещание снято: игрок отказался или уволен. 02.04.2007: продление Свиркову ($950) висело и после его увольнения — «свободно $0»."""
    d = json.load(open(OFFERS, encoding="utf-8")) if OFFERS.exists() else {}
    if d.pop(str(uid), None):
        __import__("safe_json").dump(d, OFFERS)


def promise(uid, name, want):
    """Записать отправленный контракт игроку — общий список для всех правил (contracts.offer_full_time)."""
    d = json.load(open(OFFERS, encoding="utf-8")) if OFFERS.exists() else {}
    d[str(uid)] = {"name": name, "want": want, "date": R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))}
    __import__("safe_json").dump(d, OFFERS)


AHEAD_DAYS = 200                     # наперёд подписывают не раньше чем за 183 дня до прихода


def promised(counted=(), skip=None):
    """$ в месяц по отправленным и ещё не подписанным контрактам. 02.12.2006: свободным игрокам и покупкам места раздали дважды —
    $8 720 при потолке $7 410: каждое правило видело только свои предложения."""
    import datetime
    import contracts as C
    if not OFFERS.exists():
        return 0
    d, mem = json.load(open(OFFERS, encoding="utf-8")), C.read_memory()
    today = datetime.date.fromisoformat(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
    total, us = 0, R.ES.find_club("FC Baranovichi")
    for u, v in d.items():
        days = (today - datetime.date.fromisoformat(v["date"])).days
        if u == str(skip) or v["name"] in counted or not 0 <= days <= AHEAD_DAYS:
            continue
        if days > OFFER_DAYS:                         # подписал наперёд, придёт, когда кончится его контракт, — место в зарплатах уже его
            try:
                if v["name"] in mem or not SC.signed_ahead(u, us):
                    continue
            except Exception as e:
                __import__("fmapi").log({"type": "alert", "text": f"Подписавший наперёд не проверен: {v['name']}", "detail": repr(e)[:150]})
                continue
        total += max(0, v["want"] - ((mem.get(v["name"]) or {}).get("wage") or 0))      # подписал — новая зарплата уже в ведомости
    return total


HOLD = Path(__file__).resolve().parent.parent / "data" / "wage_hold.json"


def held(skip=None):
    """Место, которое освободили увольнением ради одного игрока: остальным правилам оно не принадлежит, пока он не пришёл. 10.07.2007 (пользователь): Карасёва и Беспанского отпустили ради Гаши (118), а деньги забрала аренда Берко (96) — Гаши даже не позвали. → $ в месяц"""
    if not HOLD.exists():
        return 0
    h = json.load(open(HOLD, encoding="utf-8"))
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    if str(h.get("uid")) == str(skip) or not 0 <= _days(gd, h["date"]) <= 21:
        return 0
    if any(p["name"] == h["name"] for p in R.squad(mode="fast", reserves=True)[1]):
        HOLD.unlink()                                 # пришёл — его зарплата уже в ведомости
        return 0
    return h["want"]


def free_room(sent, skip=None):
    """Свободно в зарплатах, $ в месяц, за вычетом тех, кому контракт уже предложен, а он ещё не приехал."""
    import datetime
    import transfer_list as TL
    gd, pl = R.squad(mode="fast", reserves=True)
    here, today = {p["name"] for p in pl}, datetime.date.fromisoformat(gd)
    paid, cap = TL.budget()
    can = __import__("money_plan").wage_room()       # 15.02.2011: потолок совета больше, чем клуб зарабатывает → берём меньшее
    cap = cap if can is None else min(cap, paid + can)
    coming = sum((v.get("contract") or {}).get("want") or 0 for v in sent.values()
                 if v.get("sent") and not v.get("over") and v["name"] not in here and 0 <= (today - datetime.date.fromisoformat(v["date"])).days <= (120 if v.get("agreed") else 30))
    path = DATA / "loans_sent.json" if "DATA" in globals() else Path(__file__).resolve().parent.parent / "data" / "loans_sent.json"
    loans = json.load(open(path, encoding="utf-8")) if path.exists() else {}      # 17.03.2006: двоим в аренду пообещали одни и те же $164
    coming += sum(v.get("pay_usd") or 0 for v in loans.values()
                  if v.get("sent") and v["name"] not in here and 0 <= (today - datetime.date.fromisoformat(v["date"])).days <= 12)
    counted = {v["name"] for v in sent.values() if v.get("sent") and (v.get("over") or v["name"] not in here and (v.get("contract") or {}).get("want"))}
    mine = json.load(open(HOLD, encoding="utf-8")) if HOLD.exists() else {}
    hold = 0 if mine.get("name") in counted or any(v["name"] == mine.get("name") and (v.get("contract") or {}).get("want") for v in sent.values() if v.get("sent")) else held(skip)
    return cap - paid - coming - promised(counted, skip) - hold


def fee_floor(ca):
    """Минимум, ниже которого клуб с игроком уровня ca не отдаст (по ответам клубов 2006–2011: от 125 — десятки тысяч,
    у Елича 137 — $275 000; оценка игры часто $0). Грубо: $2 000 за пункт уровня выше 100, не меньше $5 000."""
    return max(5000, round(2000 * max(0, (ca or 0) - 100), -3))


QUOTA_STRETCH, QUOTA_BUDGET = 1.5, 0.5     # 20.12.2026: белорус под квоту — до 1,5 нашей ставки (Дащук: ставка $150 000, клуб просил $180 000, потолок был $0)


def talent_cap(v):
    """Потолок за талант, как при первой ставке (prospects.fee_cap); None — не посчитался (нет в памяти)."""
    try:
        import prospects as P
        uid = next(int(u) for u, w in json.load(open(SENT, encoding="utf-8")).items() if w.get("name") == v["name"] and w.get("prospect"))
        pv = SC.by_uid(uid)
        ca, pa = struct.unpack("<hh", M.mem(pv + 0x14, 4))
        age = R.ES.read_player(pv, R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))["age"]
        lvl = P.future(ca, pa, age, __import__("character").growth(pv))
        return P.fee_cap({"in3": lvl, "ca": ca}, __import__("wage_ask").ask(pv) or 0)
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": f"Потолок за талант не посчитан: {v.get('name')}", "detail": repr(e)[:150]})
        return None


def deal_cap(v):
    """Потолок цены в ответе клуба. Белорус под квоту (основу не усиливает, gain ≈ 0) раньше получал price_cap(0) = $0 →
    «отказываемся» и сорванное предложение; ему — до QUOTA_STRETCH нашей ставки, но не больше трети свободного бюджета."""
    # 08.08.2011, Ахмети (118/172): звали с потолком по будущей цене (prospects.fee_cap), а ответ клуба мерили другим — по «пользе» 0,38,
    # которая выводилась из ставки $0 → $29 980; то же с Валенсией 17.03.2011 ($61 000 при $28 632). Потолок один — тот, с которым звали
    if v.get("prospect") and not v.get("free") and v.get("fee_cap") is None:
        v["fee_cap"] = talent_cap(v)                  # ставка ушла до этой правки
    cap = max(deal_price_cap(v), v.get("fee_cap") or 0)
    if v.get("quota"):
        try:
            room = round(QUOTA_BUDGET * max(0.0, budget_usd()[0] - pending_usd()) / real())
        except Exception:
            room = 0
        cap = max(cap, min(round(QUOTA_STRETCH * (v.get("usd") or 0)), room or 10 ** 9))
    return cap


def save_sent(sent):
    """20.12.2026: прогон остановили посреди json.dump — transfers_sent.json стал пустым (21.12.2013), все покупки встали.
    Запись атомарная: во временный файл и замена."""
    tmp = SENT.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(sent, f, ensure_ascii=False, indent=1)
    __import__("os").replace(tmp, SENT)


ASK_GUESS = {}


WAGE_MAX_FN, WAGE_MAX_SIZE = 0xBA4630, 9270      # CLUB_FINANCE vt+0x28 (out, персона, 1 = игрок, статус 0–7, 1) → предел совета, единицы зарплаты
_WAGE_BUF = {}


def game_cap(uid):
    """Сколько $ в месяц совет разрешит этому игроку — ответ самой игры, лучший из восьми статусов. 24.02.2009: Забара 1 900, Симович и
    Аль-Хутан как в окнах; новичку сейчас $2 029. None — не спросили."""
    try:
        import export_state as E
        import scout as SC
        pv = SC.by_uid(int(uid))
        fin = M.u32(E.find_club("FC Baranovichi") + 0x118)
        if not pv or not fin:
            return None
        if _WAGE_BUF.get("pid") != M._pid:
            _WAGE_BUF.update(pid=M._pid, at=int(M.get("/alloc", size=64)["addr"], 16))
        got = [M.safe_ask(WAGE_MAX_FN, fin, (_WAGE_BUF["at"] + k, pv + 0xD4, 1, k, 1), size=WAGE_MAX_SIZE) for k in range(8)]
        return round(max(x for x in got if x < 2 ** 31) * 7.6) or None
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": f"Предел зарплаты у игры не спросили (uid {uid})", "detail": repr(e)[:150]})
        return None


def board_cap(days=365, uid=None):
    """Самый большой предел совета на игрока, какой показывали окна контрактов за days дней (data/wage_compare.jsonl); None — данных нет."""
    import datetime
    if uid and (exact := game_cap(uid)):
        return exact
    try:
        import export_state as E
        today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
        rows = [json.loads(l) for l in open(HERE.parent / "data" / "wage_compare.jsonl", encoding="utf-8") if l.strip()]
        lims = [r["board_limit"] for r in rows if r.get("board_limit") and 0 <= (today - datetime.date.fromisoformat(r["date"])).days <= days]
        # 20.12.2026: предел зависит от наших денег — у Эрнандеса $12 500 (24.12.2013) → $11 250 (30.12, после оплаты стадиона);
        # Мохика 01.01.2014 — $11 250, а board_cap по максимуму за год давал $16 000 → сорванное. Свежие окна (30 дней) — их максимум
        fresh = [r["board_limit"] for r in rows if r.get("board_limit") and 0 <= (today - datetime.date.fromisoformat(r["date"])).days <= 30]
        # 20.02.2009: предел $1 300 — просто запрос запасного (окно пишет предел = запросу), а 12.12.2008 совет разрешал $1 900. Настоящий
        # предел виден, только когда он выше запроса → последнее такое окно за год; остальные окна — лишь «не меньше»
        real_ = [(r["date"], r["board_limit"]) for r in rows if r.get("board_limit") and r.get("window_want") and r["board_limit"] > 1.02 * r["window_want"]
                 and 0 <= (today - datetime.date.fromisoformat(r["date"])).days <= days]
        if real_:
            return max([max(real_)[1]] + fresh)
        return max(fresh) if fresh else (max(lims) if lims else None)
    except Exception:
        return None


CLUB_PRICE_FN = 0x98F4D0      # 21.12.2026 (агент + проба 25.08.2015): цена клуба A (£) = игрок->vt+0x24(клуб-продавец, клуб-покупатель, 0, 1, 1), ret 0x14
ACCEPT = 0.95                 # ставка ≥ 0,95·A — клуб принимает сразу (0x891DF0); ниже m·A и A − 100 000 £ — отказ без встречной


def club_price_usd(uid):
    """Сколько клуб игрока хочет за него сейчас, $ (×1,9 к фунтам). None — свободный / наш / не прочитали. Хук ≥ 0.8.2 (5 аргументов)."""
    try:
        import scout as SC
        # 12.09.2006: взятого в аренду (Сорочинский) в общем списке чужих игроков нет — он в нашем составе → цена не читалась, тревога
        pv = SC.by_uid(int(uid)) or next((p["ptr"] for p in R.squad(mode="fast", reserves=True)[1] if M.u32(p["ptr"] + 0xEC) == int(uid)), None)
        if not pv:
            return None
        t = M.u32(pv + 0x148)                                     # команда по контракту (MEMORY_MAP)
        seller = M.u32(t + 0x38) if M.rtti(t) == ".?AVTEAM@@" else t if M.rtti(t) == ".?AVCLUB@@" else None
        if not seller or M.rtti(seller) != ".?AVCLUB@@":
            return None
        ours = _OUR_CLUB.get("c")
        if ours is None:
            ours = _OUR_CLUB["c"] = next(c for c in M.fixed("CLUB")[0] if M.rtti(c) == ".?AVCLUB@@" and M.fm_string(c + 0x20) == "FC Baranovichi")
        if seller == ours:
            return None
        r = M.get("/call", ro=1, fn=hex(CLUB_PRICE_FN), this=hex(pv), args=",".join(hex(a) for a in (seller, ours, 0, 1, 1)))
        a = int(r["ret"], 16)
        a = a - 2 ** 32 if a >= 2 ** 31 else a
        return round(a * 1.9) if a >= 0 else None      # 24.02.2009: 0 — клуб отдаст даром (Аветисян MC 115/148; так пришли Джуринский и Прямицин), а не «не прочитали»
    except Exception as e:
        import fmapi
        fmapi.log({"type": "alert", "text": f"Цена клуба не прочитана (uid {uid})", "detail": repr(e)[:150]})
        return None


_OUR_CLUB = {}


def approach(x, usd, send, why, years=None, max_wage=1500, up_to=None):
    """Позвать игрока: есть клуб — предложение клубу, нет клуба — сразу контракт (23.06.2007: троих без клуба звали через их клуб). → {sent, error, over_budget}"""
    if not x["free"]:
        # 21.12.2026 (сорванное: Гусейнов, 26.07.2015 — ставка $284 000, клуб хотел £616 037 ≈ $1,17 млн, отказ без встречной): цену клуба
        # знаем до ставки. Выше нашего потолка — не зовём; иначе ставка не ниже ACCEPT·A — клуб принимает сразу, встречных и отмен нет
        want = club_price_usd(x["uid"])
        if x.get("team_gain") and x.get("worth") is None:
            x["worth"] = brings(x["uid"], x["team_gain"]) + idle_worth(x["team_gain"])
        if want is not None:
            g = x.get("gain") or x.get("team_gain")
            cap = up_to or (deal_price_cap(x) if g else round(0.33 * spendable() / real()))
            if (x.get("team_gain") or 0) >= KEY_BUY_GAIN:     # 22.12.2026: ключевому — и из денег клуба (мод M10), не только из бюджета совета
                try:
                    spare = budget_usd()[1] - pending_usd() - base_fund()      # из денег клуба — только сверх копилки на базу
                except Exception as e:
                    __import__("fmapi").log({"type": "alert", "text": "Копилка на базу не посчитана", "detail": repr(e)[:150]})
                    spare = 0
                cap = max(cap, round(min(spare / real(), (KEY_SHARE * budget_usd()[1] - pending_usd()) / real())))
                cap = min(cap, round(x["worth"] / real()))      # доля счёта — сколько можем, worth — сколько стоит
            need = round(ACCEPT * want / 1000 + 0.5) * 1000
            # 23.12.2026 (25.12.2017: FC — клуб хочет $1,12 млн, ставка 0,95 = $1,066 млн при потолке $1,057 млн, разница <1 % — не позвали):
            # до PRE_STRETCH потолка зовём, если деньги позволяют (allow), — как STRETCH после ответа клуба
            if cap < need <= PRE_STRETCH * cap:
                cap = need
            if need <= cap and not allow(need, x.get("team_gain") or 0):      # причину (деньги, ждём 14 февраля) уже записал allow
                return {"error": f"клуб хочет ${want:,} — по цене подходит, покупку отложили", "skipped": True}
            if need > cap:
                import fmapi
                fmapi.log({"type": "review", "text": f"Не зовём {x.get('name')}: клуб хочет ~${want:,}",
                           "detail": f"наш потолок ${cap:,} — ставку отклонили бы (цена клуба 0x98F4D0)"})
                return {"error": f"клуб хочет ${want:,}, потолок ${cap:,}", "skipped": True}
            usd = max(usd, need)
        # 18.12.2026 (пользователь): Елич (137) — позвали за $0 (оценка игры $0), клуб
        # попросил $275 000 при нашем потолке $55 982 → отмена. За игрока с клубом — не ниже минимума по уровню; дороже, чем можем, —
        # не зовём вовсе
        # 20.02.2009: цена клуба известна точно (Сицяк — $6 924), а минимум «по уровню» требовал $40 000 → он только когда цену не прочитали
        floor = fee_floor(x.get("ca"))
        if want is None and usd < floor:
            g = x.get("gain") or x.get("team_gain")
            cap = up_to or (deal_price_cap(x) if g else round(0.33 * spendable() / real()))   # таланты — до трети бюджета
            if floor > cap or not allow(floor, x.get("team_gain") or 0):
                import fmapi
                fmapi.log({"type": "review", "text": f"Не зовём {x.get('name')}: клуб за уровень {x.get('ca')} попросит от ${floor:,}",
                           "detail": f"наш потолок ${cap:,} — предложение пришлось бы отменить"})
                return {"error": f"минимум ${floor:,} выше потолка ${cap:,}", "skipped": True}
            usd = floor
    if not x["free"] and max_wage:                   # 19.12.2026 (метрика сорванных): Арриаза и Макдугалд — клубы согласились, а игроки
        try:                                          # попросили $2 000 / $2 100 при пределе $1 700 → отзыв. Запрос зарплаты знаем до ставки
            import contracts as C
            import scout as SC
            import wage_ask
            w = wage_ask.ask(SC.by_uid(x["uid"]))
            # 19.12.2026: Тамаш (Спартак М, 08.01.2013) — запрос не посчитался, а получает он $21 500 при нашем пределе $17 250 → агент:
            # «не потянете», ставка отозвана. Нынешняя зарплата (оценка рынка x["wage"]) тоже не может быть выше предела
            w = max(w or 0, x.get("wage") or 0) or None
            ASK_GUESS[x["uid"]] = w                       # 20.12.2026: Умаров — прогноз ниже, попросил $16 000; сверять прогноз с окном
            # 20.12.2026: сверка wage_compare — прогноз точен (±1 %), а предел совета на игрока у нас не выше $16 000; Квиньонес просил
            # $17 000, Умаров $24 500 → отзыв, сорванное. Запрос выше предела совета — не зовём
            lim = board_cap(uid=x["uid"])
            if w and lim and w > lim:
                import fmapi
                fmapi.log({"type": "review", "text": f"Не зовём {x.get('name')}: попросит ~${w:,} в месяц, совет разрешает до ${lim:,}",
                           "detail": "предел совета на игрока (по окнам контрактов); прогноз wage_ask ±1 %"})
                return {"error": f"запрос ${w:,} выше предела совета ${lim:,}", "skipped": True}
            if w and w > C.DEAL_ASK * max_wage:
                import fmapi
                fmapi.log({"type": "review", "text": f"Не зовём {x.get('name')}: попросит ~${w:,} в месяц",
                           "detail": f"для нас стоит до ${round(max_wage):,} (доводим до ×{C.DEAL_ASK}) — сделку пришлось бы отозвать"})
                return {"error": f"зарплата ~${w:,} выше предела ${round(max_wage):,}", "skipped": True}
        except Exception as e:                        # 21.12.2026: молча пропущенная проверка = сорванное предложение — хотя бы видно
            import fmapi
            fmapi.log({"type": "alert", "text": f"Проверка зарплаты перед ставкой не выполнена: {x.get('name')}", "detail": repr(e)[:150]})
    if not (x["free"] and send):
        return buy(x["uid"], usd, send=send, why=why, up_to=up_to, gain=x.get("team_gain") or 0)
    import willing as _W
    if _W.pending(x["uid"], R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))):
        return {"error": "контракт уже предложен, ждём ответа", "skipped": True}
    import scout as SC                                 # ниже в этой функции SC — местное имя: без импорта здесь падало (21.08.2013)
    pv = SC.by_uid(x["uid"])
    if pv and pv not in set(SC.free_agents()):                       # есть клуб: звать напрямую можно, только если контракт кончается и нового ещё нет
        import datetime
        if not SC.pre_contract(pv, datetime.date.fromisoformat(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))):
            return {"error": "есть клуб, напрямую звать нельзя (контракт долгий или уже договорился)", "skipped": True}
    try:
        import contracts as C
        o = C.offer_full_time(x["uid"], years=years or C.term(x.get("age") or C.age_of(x["uid"]), x.get("pa"), uid=x["uid"]), why=why, good=True, max_wage=max_wage)
    except Exception as e:
        o = {"error": f"{type(e).__name__}: {e}"[:150]}
    return {"sent": not o.get("error") and not (o.get("sent") or {}).get("error"), "error": o.get("error"), "over_budget": o.get("over_budget"), "want": o.get("want")}


def expect(uid, years=1.5):
    """Во что игрок обойдётся в месяц: его запрос с учётом разовой выплаты при подписании (wage_guess.lowest). Срок 1,5 года: длиннее — если поместится (contracts.offer_full_time)."""
    years = min(years, 1.5)
    import datetime
    import wage_guess as G
    today = datetime.date.fromisoformat(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
    a = (json.load(open(ASKS, encoding="utf-8")) if ASKS.exists() else {}).get(str(uid))
    if a and a.get("want") and 0 <= (today - datetime.date.fromisoformat(a["date"])).days < 120:
        return round(G.lowest(a["want"], today, years))     # 30.06.2008: Виса сам назвал $1 700, а расчёт wage_ask дал $3 253 → «не потянем», хотя место уже освободили (Брещенко уволен за $35 тыс.) — названная игроком цена важнее расчёта
    # 21.12.2026: Кинг (DC 159, +1,2) просил $900 (окно контракта 22.02.2015), а в wage_asks не попал; wage_ask дал $30 257 →
    # has_room «пока не берём» при $31 318 свободных — клуб согласился, а мы отозвали. Названный в окне запрос — из transfers_sent
    try:
        v = (json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}).get(str(uid)) or {}
        w = (v.get("contract") or {}).get("want") or v.get("last_want")
        if w and 0 <= (today - datetime.date.fromisoformat(v["date"])).days < 120:
            return round(G.lowest(w, today, years))
    except Exception:
        pass
    pv = SC.by_uid(uid)
    exact = __import__("wage_ask").ask(pv) if pv else None
    if exact:
        return round(G.lowest(exact, today, years))
    want = G.guess(pv) if pv else pay("team")
    return round(G.lowest(want, today, years))


def open_room(sent, skip=None):
    """Место в зарплатах под НОВОЕ предложение клубу: свободное минус ожидаемые зарплаты всех, за кого клубы ещё думают.
    25.06.2007 (пользователь): при свободных $842 предложения
    ушли по пятерым — каждое правило видело полный остаток, а зарплату сверяли только после согласия клуба."""
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    here = {p["name"] for p in R.squad(mode="fast", reserves=True)[1]}
    wait = [u for u, v in sent.items() if u != str(skip) and v.get("sent") and not v.get("free")      # контракт свободному уже в promised()
            and not v.get("over") and not (v.get("contract") or {}).get("want")
            and v["name"] not in here and 0 <= _days(gd, v["date"]) <= 14]
    return free_room(sent, skip=skip) - sum(expect(int(u), 3.5 if sent[u].get("prospect") else 2.5) for u in wait)


_HOLES = {}


def hole_roles():
    """Позиции без своего здорового игрока (willing.holes), раз в игровой день."""
    gd = M.u32(R.ES.CURRENT_DATE)
    if _HOLES.get("d") != gd:
        try:
            _HOLES.update(d=gd, roles=[h[0] for h in __import__("willing").holes()])
        except Exception:
            _HOLES.update(d=gd, roles=[])
    return list(dict.fromkeys(_HOLES["roles"]))


def fits(uid, sent, name="", years=2.5):
    """Можно ли звать: поместится ли его зарплата вместе со всеми, кого уже позвали. Не поместится — предложение не отправляем."""
    import fmapi
    need, room = expect(uid, years), open_room(sent, skip=uid)
    empty = hole_roles()
    if empty and need <= room:                        # 24.07.2007: справа пусто, а последние деньги ушли на левого → сначала закрываем дыру
        try:
            q = R.ES.read_player(SC.by_uid(uid), R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
            if not any(R.familiarity(q["position_raw"], r) >= 0.9 for r in empty):
                fmapi.log({"type": "review", "text": f"{name or uid}: подождёт, сначала нужен {', '.join(empty)}", "detail": f"там нет своего здорового игрока; свободно ${max(0, round(room)):,}"})
                return False
        except Exception:
            pass
    if need <= room:
        return True
    fmapi.log({"type": "review", "text": f"{name or uid}: предложение не отправляем, не влезает в зарплаты", "detail": f"ждём около ${need:,} в месяц, свободно с учётом уже отправленных ${max(0, round(room)):,}"})
    return False


def _days(a, b):
    import datetime
    return (datetime.date.fromisoformat(a) - datetime.date.fromisoformat(b)).days


def has_room(uid, sent):
    """Хватит ли места в зарплатах на этого игрока. 08.08.2007: место придерживали самому нужному (Маседа), троим согласным отказали, а он
    запросил выше лимита совета — не пришёл никто → кто первым согласился и помещается, тому и контракт."""
    v = sent.get(str(uid)) or {}
    if v.get("swap"):                                 # место под него освободим, когда увидим запрос в окне контракта (answers → swap_wages.freed)
        return True
    room = free_room(sent, skip=uid)
    h = json.load(open(HOLD, encoding="utf-8")) if HOLD.exists() else {}
    if str(h.get("uid")) == str(uid) and h.get("want"):   # 30.06.2009: под Мвамбу место держали ($685, свободно $767), а мерили общей нормой ($1 100) — Велиза уволили ($45 000) зря
        return room >= h["want"]
    if v.get("prospect"):                             # пока ждём ответа клубов по игрокам основы, место держим для одного из них
        gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
        wait = [x for x in sent.values() if x.get("market") and x.get("sent") and not x.get("over") and not x.get("contract") and 0 <= _days(gd, x["date"]) <= 10]
        # 19.12.2026: Кравцов дважды (23.12.2011, 11.01.2012): позвали по fits (его запрос помещался), клуб согласился — а здесь мерили
        # нормой pay("prospect") → «пока не берём», отзыв. Мерка одна — его собственный ожидаемый запрос, как в fits
        return room >= _need(uid, pay("prospect")) + (pay("team") if wait else 0)
    return room >= _need(uid, pay("team"))


def _need(uid, norm):
    """Сколько он попросит (expect, как в fits), а если не считается — норма."""
    try:
        return expect(uid, 3.5) or norm
    except Exception:
        return norm


def retry_plain(sent):
    """20.08.2010, Ортис: после отмены переговоров (клуб хотел % от продажи) повторное предложение не встало дважды подряд,
    а через 5 дней то же предложение ставится без ошибки (проверено 25.08 сухим прогоном). Повторяем один раз на следующий день и позже."""
    import datetime
    import fmapi
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    for uid, v in sent.items():
        if not (v.get("plain_tried") and not v.get("sent") and not v.get("plain_again") and str(v.get("error") or "").startswith("сумма или тип")):
            continue
        if v.get("date") and (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(v["date"])).days > 30:
            continue
        if v.get("plain_at") and gd <= v["plain_at"]:   # 26.08.2010, Горбунов: повтор ушёл в тот же день — тот же сбой; ждём хотя бы до завтра
            continue
        usd = v.get("plain_usd") or int(round((v.get("usd") or 0) * 1.1, -3))
        if not usd or not allow(usd):
            continue
        v["plain_again"] = gd
        r = approach({"uid": int(uid), "name": v["name"], "free": False, "role": v.get("role")}, usd, True,
                     f"Покупка: {v['name']} — повторяем чистую сумму ${usd:,} без процента", max_wage=v.get("max_wage") or 1500,
                     up_to=v.get("plain_cap") or deal_price_cap(v))
        v.update(sent=r.get("sent"), error=r.get("error"))
        fmapi.log({"type": "decision" if r.get("sent") else "alert", "text": f"Покупка: {v['name']} — повторное предложение ${usd:,}",
                   "detail": r.get("error") or "ушло"})
        save_sent(sent)
        return True
    return False


def answers():
    """Каждый день: разрешили говорить с игроком → контракт; назвали цену → платим, если она стоит своего прироста."""
    import contracts as C
    import fmapi
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    try:
        if __import__("swap_wages").again(sent):
            return True
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Обмен зарплат: второй шаг не вышел", "detail": repr(e)[:200]})
    try:
        if retry_plain(sent):
            return True
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Повторное предложение без процента не вышло", "detail": repr(e)[:200]})
    if not any(v.get("sent") and (not v.get("over") or str(v["over"]).startswith("ответ не разобран")) for v in sent.values()):
        return False                                  # 15.02.2009: Мвапе ошибочно «over» — письмо о переговорах не читали, игра стояла
    if pending_usd() > budget_usd()[0]:               # на всех, кто в пути, а не на последнюю заявку
        allow(0)
    got = letters()
    if not got or not got[0]:
        return False
    L_, seen = got
    acted = False
    # 02.02.2008: в один день согласились клубы Мулунги (на вырост) и Маседы (основа +3,0), место досталось первому письму → сначала основа, по приросту
    import prospects
    value = {}

    def rank(tx):                                     # 03.04.2008: не «основа раньше вырост», а польза сейчас и через три года вместе
        for u, v in sent.items():
            if not v.get("over") and about(v["name"], tx):
                if u not in value:
                    try:
                        value[u] = (prospects.long_value(u) or {}).get("value") or 0
                    except Exception:
                        value[u] = v.get("gain") or 0
                return -value[u]
        return 0
    for addr, _, key, tx in sorted(L_, key=lambda x: rank(x[3])):
        seen.add(key)
        cand = [(u, v) for u, v in sent.items() if about(v["name"], tx) and (not v.get("over") or "permission to discuss a contract" in (tx or ""))]
        # 24.02.2009: письмо о Min Min Tun отнесли к Myo Zaw Tun (наш с 2008, та же фамилия) — сначала полное имя, потом свежие
        cand.sort(key=lambda c: (c[1]["name"] not in (tx or ""), -int(str(c[1].get("date", "0"))[:10].replace("-", "") or 0)))
        who = cand[0] if cand else None     # «Baranov» не в «Baranovichi»
        if not who:
            if "permission to discuss a contract" in (tx or "") and "have cancelled" not in tx:      # никого из нашего списка: письмо держит дату — отзываем и говорим об этом
                fmapi.log({"type": "alert", "text": "Клуб согласен, но игрока нет в нашем списке — отзываем", "detail": f"{tx[:200]} | отозвано: {withdraw(addr)}"})
                acted = True
            continue
        uid, v = who
        v.pop("over", None)                           # 13.03.2006: Ройеро вычеркнули, а клуб разрешил говорить — письмо держало игру
        if "permission to discuss a contract" in tx and not has_room(uid, sent):
            off = withdraw(addr)                       # письмо держит игру — отвечать надо сразу
            sent.pop(uid, None)                        # не «отказ», а нехватка места: освободится — сможем позвать снова
            fmapi.log({"type": "decision" if off else "alert", "text": f"Покупка: {v['name']} — пока не берём", "detail": f"в зарплатах свободно ${free_room(sent):,}"})
            acted = True
        elif "permission to discuss a contract" in tx:
            r = contract_from_letter(addr, int(uid), f"Покупка: контракт {v['name']}, клуб согласен на ${v['usd']:,}", max_wage=wage_now(uid, v), push=bool(v.get("retried")) and not v.get("len_refused"))
            v["contract"] = {k: r.get(k) for k in ("want", "limit", "error", "sent")}
            if r.get("over_budget"):                   # 16.11.2007: места в зарплатах нет → сразу отзываем, это не отказ игрока: освободится — позовём снова
                off = withdraw(addr)
                sent.pop(uid, None)
                remember_ask(uid, v["name"], r.get("want"))
                fmapi.log({"type": "decision" if off else "alert", "text": f"Покупка: {v['name']} — пока не берём", "detail": str(r["error"])})
                if v.get("swap") and r.get("want"):     # клуб согласен, запрос известен — вот теперь можно освобождать место
                    save_sent(sent)
                    __import__("swap_wages").freed({"uid": int(uid), "name": v["name"], "usd": v["usd"], "role": v.get("role"), "gain": v.get("gain"), "free": False}, r["want"], v["swap"])
            elif r.get("error"):                         # не вышло — письмо остаётся неразобранным, повторим
                seen.discard(key)
                v["tries"] = v.get("tries", 0) + 1
                if v["tries"] >= 3 or str(r["error"]).startswith("дорого"):
                    seen.add(key)
                    off = withdraw(addr)               # письмо без ответа не пускает игру дальше (Браво, 05.04.2007)
                    v["over"] = str(r["error"])
                    fmapi.log({"type": "review" if off else "alert", "text": f"Покупка: контракт {v['name']} не предложен" + (", предложение отозвано" if off else ", отозвать не вышло"), "detail": str(r["error"]) + f"; прогноз запроса ${ASK_GUESS.get(int(uid)) or '?'}; окно: {(r.get('top') or '')[:300]}"})
            acted = True
        else:
            m = re.search(r"(?:in excess of|starting at|deal worth|want|for|around) \$([\d,.]+)(K|M)?", tx)
            ask = round(float(m[1].rstrip(".").replace(",", "")) * {"K": 1e3, "M": 1e6}.get(m[2], 1)) if m else None
            if re.search(r"have accepted the \$[\d,.]+[KM]? offer", tx or ""):      # 15.02.2009: «Nchanga Rangers have accepted the $21K offer» — согласие, ждём письма о переговорах
                v["accepted"] = True
                if unanswered(addr):                  # текст прежнего письма: к этому вернёмся
                    seen.discard(key)
                fmapi.log({"type": "review", "text": f"Покупка: {v['name']} — клуб принял наше предложение", "detail": tx[:200]})
                continue
            if ask is None and re.search(r"want no (?:initial )?fee|for free|free transfer", tx or ""):      # 24.06.2008, Виса: «FC Sibiu want no initial fee» — это $0, а не «не разобрали»
                ask = 0
            cap = deal_cap(v)
            if ask and v.get("agreed_usd") == ask:    # второе такое же письмо: на эти деньги уже согласились
                continue
            # 19.12.2026 (пользователь): Дельгадо — просили $80 000 при потолке $66 800 → отмена.
            # До STRETCH × потолка соглашаемся (раз уже позвали — доводим), выше — отмена
            # 19.12.2026: Аделейе (16.02.2012) — просили $475 000 при потолке $777 920 → «отказываемся»: allow складывал ответ клуба
            # с pending_usd, где уже лежит наша же ставка $389 000 (игрок засчитан дважды). Проверяем только доплату
            extra = lambda a: max(0, a - (v.get("usd") or 0) if v.get("sent") and not v.get("over") else a)
            if ask is not None and cap < ask <= STRETCH * cap and allow(extra(ask), going=True):
                cap = ask
            if ask is not None and ask <= cap and allow(extra(ask), going=True):
                import fmui as U
                open_letter(addr)
                b = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Respond"]
                if not b:
                    continue
                U.press_addr(b[0]["addr"], None, f"Respond: {v['name']}")
                r = accept_demands(cap, why=f"Покупка: {v['name']} — клуб просит ${ask:,}, соглашаемся (потолок ${cap:,})")
                if r.get("sell_on") and not v.get("plain_tried"):
                    r = plain_offer(int(uid), v, ask, cap, r["sell_on"])
                v.update(usd=ask, sent=r.get("sent"), error=r.get("error"), **({"agreed_usd": ask} if r.get("sent") and not r.get("plain") else {}))
                acted = True
            elif ask is None and ("rejected the contract offer" in tx or "dismissed" in tx and "contract offer" in tx):      # 23.12.2026: Агиус — «dismissed … contract offer» тоже переговоры игрока
                # 19.12.2026: Плаксонный (08.03.2013) — «has rejected the contract offer… basic wage unacceptable» это переговоры о зарплате
                # (их ведёт staff/contract negotiate, и 11.03 он подписал), а не ответ клуба → не помечаем «отказываемся»
                continue
            else:
                v["over"] = f"просят ${ask:,}, потолок ${cap:,}" if ask is not None else "ответ не разобран: " + tx[:120]
                if ask:
                    v["club_ask"] = ask
                fmapi.log({"type": "review", "text": f"Покупка: {v['name']} — отказываемся", "detail": v["over"]})
        save_sent(sent)
    json.dump(sorted(seen), open(DONE, "w", encoding="utf-8"))
    return acted


if __name__ == "__main__" and sys.argv[1:2] == ["answers"]:
    sys.stdout.reconfigure(encoding="utf-8")
    print(answers())
elif __name__ == "__main__" and sys.argv[1:2] in (["plan"], ["run"]):
    sys.stdout.reconfigure(encoding="utf-8")
    print(run(send=sys.argv[1] == "run"))
elif __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = find()
    print(r["date"], "согласны на переход:", len(r["list"]))
    for x in r["list"][:24]:
        print(f"{x['name']:22}{x['age']:3} CA {x['ca']:3} PA {x['pa']:3} {x['role']:3} команде +{x['team_gain']} {x['club']:20} цена ${x.get('value')} бюджет {x.get('budget')} {x.get('error') or ''} интерес {x['interest_buy']}")
