"""Хватит ли клубу денег до весны (15.12.2026): в первой лиге почти весь доход — домашние матчи, а с середины ноября до апреля их нет.
  python money_plan.py — прогноз по месяцам до следующего сезона → data/money_plan.json
Источник: CLUB_FINANCE, накопители текущего месяца (B, +0xE4..): +0xF4 зарплаты игроков, +0xFC зарплаты штаба, +0xF0/+0x110 прочие расходы,
+0x10C расходы матча, +0x118 и +0x11C деньги домашнего матча, +0x134 телеправа (02.04.2007: £1 923 в неделю = £100 000 / 52 у клубов Высшей
лиги, £961 у Первой — платят еженедельно, а не разом в апреле), +0x140 спонсор (раз за договор). Зарплаты игроков берём из действующих контрактов."""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "fmhook"), str(HERE.parent / "auto"), str(HERE)]
import export_state as E     # noqa: E402
import fmlayout as L         # noqa: E402
import fmmem as M            # noqa: E402

DATA = HERE.parent / "data"
USD = 1.9
SEASON_START = (4, 1)        # первый домашний матч нового сезона — апрель
RESERVE_USD = 30000          # ниже этого новых зарплат не берём


def month_ends(d, stop):
    while d < stop:
        n = datetime.date(d.year + d.month // 12, d.month % 12 + 1, 1)
        yield min(n, stop)
        d = n


def staff_wages():
    """Сумма зарплат штаба по контрактам, $ в месяц: новые тренеры попадут в расходы только в следующем месяце."""
    import staff_special as P
    call = lambda vb, off, a="": int(M.get("/call", ro=1, fn=hex(M.u32(M.u32(vb) + off)), this=hex(vb), args=a)["ret"], 16)
    P.club_people()                                   # свои сотрудники → P._OURS["rows"]
    team = M.u32(M.u32(E.find_club("FC Baranovichi") + 0x68))
    arr, n = M.u32(team + 0xA4), M.u32(team + 0xA8) & 0xFF        # тренеры команды; физио, скауты и прочие — по списку людей клуба
    people = set(struct.unpack(f"<{n}I", M.mem(arr, 4 * n))) | {p + 0x110 for p in P._OURS["rows"] or ()}
    total = 0
    for o in people:
        try:
            vb = o + 0x34
            k = call(vb, 0x174, hex(call(vb, 0xFC)))
            total += struct.unpack("<i", M.mem(k + 0x10, 4))[0] * 7.6 if k else 0
        except Exception:
            continue
    return total


def works_paid():
    """Наши стройки: {дата: £} — оплата разовая, в месячный расход не входит."""
    try:
        return {w["date"]: w.get("cost") or 0 for w in json.load(open(DATA / "develop.json", encoding="utf-8")).get("done", [])}
    except (OSError, ValueError):
        return {}


def per_game(hist):
    """Чистый сбор одного домашнего матча, $ — среднее за последние GATE_MONTHS месяцев, где они были. 20.05.2007: по одному месяцу прогноз
    счёта к ноябрю прыгал с $520 тыс. (апрель, матч $23 тыс.) на $382 тыс. (май, $17 тыс.)."""
    days, money, games, months = home_days(), 0.0, 0, 0
    real = _gate_facts(days)
    if len(real) >= 4:
        return real[len(real) // 2] if len(real) % 2 else (real[len(real) // 2 - 1] + real[len(real) // 2]) / 2
    for k in sorted(hist, reverse=True):
        n = sum(d[:7] == k for d in days)             # товарищеские сюда не входят
        if n and hist[k].get("gate"):
            money, games, months = money + hist[k]["gate"] - hist[k]["match_cost"], games + n, months + 1
            if months >= GATE_MONTHS:
                break
    return money / games if games else 12000


GATE_MONTHS = 3
GATE_LAST = 8                # по стольким последним домашним матчам


def _gate_facts(days):
    """На сколько вырос счёт за домашний матч, $ — по истории счёта (finance_track), по возрастанию. 05.09.2009: в статье «сборы» августа лежала
    и доля сбора за выезд к Kilmarnock ($262 тыс.), и прогноз ждал $64 тыс. с каждого домашнего матча; на деле — около $31 тыс.
    Берём промежутки между записями, где сыгран ровно один матч — домашний; медиана не замечает призовых и разовых трат."""
    try:
        track = json.load(open(DATA / "finance_track.json", encoding="utf-8"))
        played = {json.loads(x)["date"] for x in (DATA / "matches.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()}
    except (OSError, ValueError, KeyError):
        return []
    out = []
    for a, b in zip(track, track[1:]):
        # запись дня матча бывает и до, и после него → матч относим к промежутку, где счёт вырос: от дня записи a включительно до b
        inside = [d for d in played if a["date"] <= d <= b["date"]]
        home = [d for d in inside if d in days]
        gain = (b["balance_gbp"] - a["balance_gbp"]) * USD
        if len(inside) == 1 and home and gain > 5000:
            out.append((home[0], gain))
    last = {}
    for d, g in out:                                  # матч попал в два соседних промежутка — берём тот, где деньги
        last[d] = max(g, last.get(d, 0))
    return sorted(g for _, g in sorted(last.items())[-GATE_LAST:])


def drift(hist, players, window=92):
    """Сколько теряет счёт за месяц без домашних матчей — по факту, $ (None — мало данных).
    05.12.2007: формула давала −$52 тыс., а счёт терял $18 тыс.: не видела слот 42 (+0x138, ~$20 тыс. в месяц) и завышала зарплаты штаба.
    Из изменения счёта вычитаем домашние матчи, призовые и крупные разовые суммы; поправка — на новые зарплаты игроков."""
    path = DATA / "finance_track.json"
    track = json.load(open(path, encoding="utf-8")) if path.exists() else []
    if len(track) < 5:                                # новая карьера: истории счёта ещё нет → считаем по формуле
        return None
    day = datetime.date.fromisoformat
    end = day(track[-1]["date"])
    track = [r for r in track if (end - day(r["date"])).days <= window]
    if len(track) < 5 or (end - day(track[0]["date"])).days < 60:
        return None
    # 21.11.2007: разовое считалось ежемесячным — стадион ($237 тыс.) оплачен в день домашнего матча, призовые Первой лиги вычтены по таблице Высшей →
    # «−$105 тыс. в месяц, к весне минус» при настоящих −$20–25 тыс. Теперь стройки возвращаем, сбор матча вычитаем, а промежуток с крупной разовой суммой не берём вовсе
    home, works, game = home_days(), works_paid(), per_game(hist)
    total, n = 0.0, 0
    for a, b in zip(track, track[1:]):
        days = (day(b["date"]) - day(a["date"])).days
        x = (b["balance_gbp"] - a["balance_gbp"] + sum(v for d, v in works.items() if a["date"] < d <= b["date"] or a["date"] == d == track[0]["date"])) * USD
        x -= game * sum(a["date"] < h <= b["date"] for h in home)
        if abs(x) > 9_500:                            # подписные новичкам ($10–26 тыс. в феврале 2008), покупка, продажа, призовые, выплата уволенному — разовое
            continue
        total, n = total + x, n + days
    if n < 45:
        return None
    old = sorted(m["players"] for _, m in sorted(hist.items())[-4:] if m["day"] >= 20 and m["players"])
    more = players - old[len(old) // 2] if old else 0.0          # зарплаты выросли после новичков → счёт будет таять быстрее
    return total / n * 30.4 - max(0.0, more)


def honest_bill():
    """Наша доплата за базы и стадион в месяц, $ (честная игра). Когда она уже видна в истории счёта, прогноз идёт по факту (drift)."""
    try:
        import honest as H
        if not H.on():
            return 0
        ours = H._ours()
        return next((usd for c, usd, _, _ in H.settle([x for x in H.belarus() if x[0] == ours], {})[0]), 0)
    except Exception:
        return 0


def home_days():
    """Даты домашних матчей, кроме товарищеских (их сбор в пять раз меньше)."""
    fr = {f["date"] for f in _friendlies()}
    try:                                              # 23.03.2008: сыгранных товарищеских в календаре уже нет, и сбор $8 тыс. считался сбором лиги → берём только лигу и кубок
        import results
        real = {r["date"] for r in results.results() if r["home"] == "Baranovichi"} | {t["date"] for t in json.load(open(DATA / "cup_ties.json", encoding="utf-8")) if t.get("home")}
        fr |= {d for d in {json.loads(x)["date"] for x in (DATA / "matches.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()} if d not in real} if real else set()
    except Exception:
        pass
    return sorted({json.loads(x)["date"] for x in (DATA / "matches.jsonl").read_text(encoding="utf-8").splitlines()
                   if x.strip() and (json.loads(x)["board"] or [""])[0] == "Baranovichi"} - fr)


def _friendlies():
    try:
        import fixtures as F
        return [f for f in F.fixtures() if "FRIENDLY" in f["comp"]]
    except Exception:
        return []


def build():
    import contracts as C
    import fixtures as F
    club = E.find_club("FC Baranovichi")
    fin = M.u32(club + L.CLUB["finance"])
    raw = M.mem(fin, 0x230)
    g = lambda o: struct.unpack_from("<i", raw, o)[0] * USD
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    players = sum((v.get("wage") or 0) for v in C.read_memory().values() if v.get("kind") != "LOAN_CONTRACT")
    hist_path = DATA / "money_months.json"                      # накопитель B обнуляется 1-го числа → храним итоги месяцев сами
    hist = json.load(open(hist_path, encoding="utf-8")) if hist_path.exists() else {}
    import mod_m5
    import next_league
    tv = mod_m5.amount(mod_m5.rating(), mod_m5.BASE if next_league.active() else mod_m5.BASE_FIRST) / 12 * USD
    cur = {"players": g(0xF4), "staff": g(0xFC), "other": g(0xF0) + g(0x110) + g(0x104), "match_cost": g(0x10C),
           "gate": g(0x118) + g(0x11C), "sponsor": g(0x134), "day": today.day,
           "slots": {hex(o): round(g(o)) for o in range(0xE4, 0x150, 4) if g(o)}}      # все статьи месяца — чтобы назвать слот 42
    hist[today.strftime("%Y-%m")] = cur
    __import__("safe_json").dump(hist, hist_path)
    full = [m for k, m in sorted(hist.items()) if m["day"] >= 20] or [cur]
    last = full[-1]                                             # последний почти полный месяц
    last_key = [k for k, m in sorted(hist.items()) if m is last][-1]
    # домашние матчи по месяцам: 1-я команда в счёте — хозяева. 28.07.2007: стадион вырос с 2500 до 4000 мест, а доход считался по прошлому
    # полному месяцу → берём самый свежий месяц, где был домашний матч
    home = {}
    for day_ in home_days():
        home[day_[:7]] = home.get(day_[:7], 0) + 1
    fresh = [k for k in sorted(hist) if home.get(k) and hist[k]["gate"] > 0]
    games = home[fresh[-1]] if fresh else 0
    per_home = per_game(hist)                          # одна формула с drift (20.05.2007)
    left = sorted({f["date"] for f in F.fixtures() if f["home"] and f["date"] > today.isoformat()})
    stop = datetime.date(today.year + (today.month >= SEASON_START[0]), *SEASON_START)
    staff = max(staff_wages(), last["staff"])
    # 23.12: оплата стадиона легла в «прочее» декабря, и прогноз повторил её каждый месяц (−$595 тыс.) → берём обычный месяц, а не разовый
    usual = sorted(m["other"] for m in full[-6:])
    other = usual[0] if len(usual) < 3 else usual[(len(usual) - 1) // 2]
    fixed = players + staff + other + honest_bill()
    bal = struct.unpack_from("<i", raw, 4)[0] * USD
    rows, d = [], today
    fact = drift(hist, players)
    # 03.04.2006: формула не видела еженедельный доход слота 42 ($7,5 тыс. в месяц) и спонсора в феврале ($192 тыс.) → «денег мало» при растущем счёте
    weekly = (last.get("slots") or {}).get("0x138", 0) * 30 / max(7, last["day"])
    tv += weekly if fact is None else 0
    for end in month_ends(today, stop):
        h = [x for x in left if d.isoformat() < x <= end.isoformat()]
        paid = fixed if end.day == 1 else 0                     # зарплаты месяца уходят к 1-му числу
        bal += len(h) * per_home + (tv * max(1, (end - d).days) / 30 - paid if fact is None else fact * (end - d).days / 30.4)
        feb = datetime.date(end.year, 2, 14)
        if d < feb <= end:
            bal += sponsor_in(feb.year)
        rows.append({"to": end.isoformat(), "home_games": len(h), "balance_usd": round(bal)})
        d = end
    low = min(r["balance_usd"] for r in rows) if rows else round(bal)
    months = max(1, len(rows))
    out = {"date": today.isoformat(), "balance_usd": round(struct.unpack_from("<i", raw, 4)[0] * USD), "players_month": round(players),
           "staff_month": round(staff), "other_month": round(other), "tv_month": round(tv),
           "drift_month": None if fact is None else round(fact), "per_home_game": round(per_home), "home_games_counted": games, "months": rows, "low_usd": low,
           "room_month": round((low - RESERVE_USD) / months)}
    __import__("safe_json").dump(out, DATA / "money_plan.json")
    return out


def sponsor():
    """Спонсор платит КАЖДЫЙ год около 10–14 февраля (CLUB_FINANCE +0x140): 14.02.2007 и 10.02.2008 — по $660 535. Раньше считали разовым. → ($, до какого года)."""
    try:
        c = next(v for k, v in json.load(open(DATA / "league_track.json", encoding="utf-8"))[-1]["clubs"].items() if "Baranovichi" in k)
        return round(c["sponsor"] * USD), c.get("until")
    except (OSError, ValueError, KeyError, StopIteration):
        return 0, None


def sponsor_in(year):
    """Сколько $ придёт в феврале года year. В год окончания договора игра СНАЧАЛА подписывает новый (0xB9A2C0: until <= год → 0xC01E00) и
    платит уже по нему: Динамо Брест (до 2008) в 2008-м получил £12 500 вместо £1 199 500. Новый зависит от репутации × рейтинга дивизиона
    (после калибровки лиг Высшая — 5, было 9) и жребия; в план — худший исход, он же самый частый (половина случаев)."""
    now, until = sponsor()
    if until is None or until > year:
        return now
    try:
        import mod_m2 as S
        club = E.find_club("FC Baranovichi")
        lg = int(M.get("/call", ro=1, fn=hex(M.u32(M.u32(club) + 0x9C)), this=hex(club), args="")["ret"], 16)
        rep = struct.unpack("<h", M.mem(M.u32(M.u32(club + 0x68)) + 0x6C, 2))[0]
        div = struct.unpack("<h", M.mem(lg + 0x6C, 2))[0]
        import economy
        import sponsors
        return round(sponsors.amount(rep * div / 20, M.mem(club + 0xEA, 1)[0], economy.home(), -500) * USD)
    except Exception:
        return round(12_500 * USD)


def prize(place):
    """Призовые Высшей лиги за место, $ (ноябрь 2007, CLUB_FINANCE +0x124 у семи клубов): 1-е 190 000, 2-е 152 000, 4-е 133 000, 7-е 104 500,
    10-е 76 000 — по 9 500 за место. Приходят сразу после последнего тура."""
    try:                                              # 13.05.2006: Первая лига — £1 700 за место (14 мест, чемпиону £23 800; мод M5), а не таблица Высшей
        import next_league
        if not next_league.active():
            return round(USD * 1700 * max(0, 15 - place))
    except Exception:
        pass
    return 190000 if place == 1 else max(0, 171000 - 9500 * place)


def our_place():
    try:
        rows = json.load(open(DATA / "state.json", encoding="utf-8"))["table"]["rows"]
        k = next(i + 1 for i, r in enumerate(rows) if "Baranovichi" in r["club"])
        if rows[k - 1].get("p", 0) >= 10:
            PLACE.write_text(json.dumps(k))
            return k
    except (OSError, ValueError, KeyError, StopIteration):
        pass
    return json.loads(PLACE.read_text()) if PLACE.exists() else 8      # в начале сезона таблица ничего не говорит — берём прошлое место


PLACE = DATA / "last_place.json"


def year(plan=None):
    """Год вперёд при нынешних зарплатах: прибыльны ли мы без разовых денег (пользователь 24.10.2007).
    Спонсор и продажи игроков не считаются: спонсор платит раз за договор. Домашних матчей — столько, сколько было за последние 365 дней.
    → {income, spend, result, steps: [{what, year_usd, once_usd}], after}."""
    p = plan or json.load(open(DATA / "money_plan.json", encoding="utf-8"))
    today = datetime.date.fromisoformat(p["date"])
    ago = (today - datetime.timedelta(days=365)).isoformat()
    games = sum(d > ago for d in home_days())
    try:                                              # товарищеские прошлых сезонов в календаре уже не видны → не больше, чем лига (13) и два кубковых
        games = min(games, len(json.load(open(DATA / "state.json", encoding="utf-8"))["table"]["rows"]) + 1)
    except (OSError, ValueError, KeyError):
        pass
    tv, gate = p["tv_month"] * 12, games * p["per_home_game"]
    spend = 12 * (p["players_month"] + p["staff_month"] + p["other_month"])
    steps = []
    try:
        w = json.load(open(DATA / "club.json", encoding="utf-8"))["money"]["wages"]
        if w.get("spare"):
            steps.append({"what": f"отпустить лишних игроков: {w.get('spare_n')}", "year_usd": round(w["spare"] * 12), "once_usd": 0})
    except (OSError, ValueError, KeyError):
        pass
    try:
        import staff_fire as S
        pay, extra = S.wages(), [r["name"] for r in S.plan()]
        total = sum(pay.get(n, (0, None))[0] for n in extra)
        if total:
            steps.append({"what": "отпустить лишних сотрудников: " + ", ".join(n.split()[-1] for n in extra), "year_usd": round(total * 12), "once_usd": 0})
    except Exception:
        pass
    try:
        import develop
        o = next(x for x in develop.options()[1] if x["what"] == "стадион")
        if o["ok"]:
            steps.append({"what": f"добавить {o['seats']} мест на стадионе", "year_usd": round(o["year_gbp"] * USD), "once_usd": round(o["cost"] * USD)})
    except Exception:
        pass
    place = our_place()
    try:                                              # 28.11.2007: второе место Первой лиги — не второе место Высшей (призовые $152 тыс. вместо ~$76 тыс.)
        import next_league
        import results
        last = [r for r in results.results() if "Baranovichi" in (r["home"], r["away"]) and r["comp"] in ("BLR_FIRST", "BLR_HIGHEST")]
        if next_league.active() and (not last or max(last, key=lambda r: r["date"])["comp"] == "BLR_FIRST"):
            place = 10
    except Exception:
        pass
    won = prize(place)
    other = 12 * p["drift_month"] - (tv - spend) if p.get("drift_month") is not None else 0      # чего формула не видит, но счёт получает
    spons = sponsor_in(today.year + (today > datetime.date(today.year, 2, 14)))      # ближайшая выплата
    res = round(tv + gate + won + other + spons - spend)
    return {"sponsor": spons, "income": round(tv + gate + won + spons + max(0, other)), "other": round(other), "tv": round(tv), "gate": round(gate), "prize": won, "place": place, "games": games, "spend": round(spend), "result": res,
            "steps": steps, "after": res + sum(x["year_usd"] for x in steps)}


WAGE_MONTHS = 24             # новый контракт живёт не меньше двух лет: столько зарплаты должны выдерживать доходы и запас на счету


def wage_room():
    """На сколько $ в месяц можно поднять зарплаты, чтобы за WAGE_MONTHS не проесть счёт: прибыль года вперёд + то, что лежит сверх денег на базу.
    15.02.2011: профессиональный клуб получил потолок $235 000 при зарплатах $59 000, а год вперёд приносит ≈$926 000 — без этой меры
    скрипт мог набрать контрактов на $1,3 млн в год больше, чем зарабатываем. Прогноза нет → None (не ограничиваем)."""
    import honest as H
    import transfer_list as TL
    try:
        m = json.load(open(DATA / "club.json", encoding="utf-8"))["money"]
        result, was = m["year"]["result"], m["wages"]["now"]
        main, youth, _ = H.levels()
        cash = struct.unpack("<i", M.mem(M.u32(E.find_club("FC Baranovichi") + L.CLUB["finance"]) + 4, 4))[0] * USD
        base = H.need_cash(main, youth) if min(main, youth) < 20 else 0
    except (OSError, ValueError, KeyError, TypeError):
        return None
    signed = TL.budget()[0] - was                       # кто пришёл после того, как построен прогноз
    return round(result / 12 + (cash - base - RESERVE_USD) / WAGE_MONTHS - signed)


DIP_USD = -60000             # короткая яма перед началом сезона, на которую согласны ради игрока, сильно усиливающего основу
KEY_GAIN = 2.0               # прирост силы основы (шкала CA/10 на 11 мест), с которого игрок «ключевой»


def key_gain():
    """Ради какого усиления согласны на короткую яму: год вперёд прибыльный — хватит +1 к силе основы, убыточный — только +2 (10.11.2007)."""
    try:
        y = json.load(open(DATA / "club.json", encoding="utf-8"))["money"]["year"]
        return 1.0 if y and y["result"] >= 0 else KEY_GAIN
    except (OSError, ValueError, KeyError, TypeError):
        return KEY_GAIN


_LOW = {}


def low_now():
    """Наименьший остаток по прогнозу. Пока дата, счёт и зарплаты те же — из памяти (30.03.2007: обмен зарплат строил прогноз 15 раз по 2 с)."""
    import time
    import export_state as E
    import transfer_list as TL
    fin = M.u32(E.find_club("FC Baranovichi") + 0x118)
    key = (M.u32(E.CURRENT_DATE), bytes(M.mem(fin + 4, 4)), bytes(M.mem(fin + 0x30, 4)), TL.budget())
    if _LOW.get("key") != key or time.time() - _LOW["at"] > 300:
        _LOW.update(key=key, at=time.time(), low=build()["low_usd"])
    return _LOW["low"]


def can_spend(gain=0.0, cost_usd=0, base=False):
    """Можно ли брать новые расходы: хватит ли денег до весны. Если прогноз не построился — не запрещаем.
    17.12: стадион ($142 тыс.) увёл прогноз в −$30 тыс. к 01.04; с апреля снова домашние матчи → ради ключевого игрока короткую яму терпим."""
    if not base and __import__("pro_status").wait(cost_usd):  # 06.05.2010: деньги к 14 февраля — профессиональный статус; базы не ждут
        return False
    try:
        low = low_now() - cost_usd
        return low >= RESERVE_USD or (gain >= key_gain() and low >= DIP_USD) or short_dip(cost_usd, gain)
    except Exception:
        return True


SHORT_DIP_FLOOR = -200000    # 22.12.2026: ниже этого в минус не уходим даже на неделю
SHORT_RECOVER = 10           # следующий месяц после дна — не меньше стольких RESERVE_USD (спонсор/ТВ пришли)


def short_dip(cost_usd=0, gain=0.0):
    """22.12.2026 (зима 2016: на счету $126 тыс., к 01.02 прогноз −$124 тыс., к 01.03 +$3,05 млн — спонсор в феврале): рынок зимнего окна
    стоял («money_plan: денег до весны» ×4), хотя провал — меньше месяца перед большим поступлением, а свободные агенты стоят только
    зарплату. Короткая яма допустима, если сразу за дном баланс снова большой и дно с новым расходом не ниже SHORT_DIP_FLOOR;
    разовый платёж за игрока — только ради ключевого (gain ≥ key_gain)."""
    p = json.load(open(DATA / "money_plan.json", encoding="utf-8"))
    ms = p.get("months") or []
    if not ms:
        return False
    i = min(range(len(ms)), key=lambda k: ms[k]["balance_usd"])
    nxt = ms[i + 1]["balance_usd"] if i + 1 < len(ms) else None
    if nxt is None or nxt - cost_usd < SHORT_RECOVER * RESERVE_USD:
        return False
    if cost_usd > RESERVE_USD and gain < key_gain():
        return False
    return ms[i]["balance_usd"] - cost_usd >= SHORT_DIP_FLOOR


def check():
    """Раз в игровой день из прогона: предупреждение, если до весны денег не хватит."""
    r = build()
    if r["low_usd"] < RESERVE_USD:
        import fmapi
        fmapi.log({"type": "alert", "text": "Деньги: до весны не хватит", "detail": f"самый низкий остаток ${r['low_usd']:,} (запас ${RESERVE_USD:,})"})
    return r


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(build(), ensure_ascii=False, indent=1))
    print(json.dumps(year(), ensure_ascii=False, indent=1))
