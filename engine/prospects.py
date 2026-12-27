"""Покупка на вырост (пользователь 16.12).
  python prospects.py      → data/prospects.json: кто согласен и каким станет у нас через три года
  python prospects.py run  → купить лучшего (не чаще раза в EVERY дней)

Прогноз — по росту НАШИХ игроков (снимки attr_snapshots за 2006/07): за год закрывается доля разрыва «потолок − уровень», но не больше MAX_YEAR пунктов.
  Хлебосолов 16 лет: 67 → 76 за 11 месяцев; Ярюхин 21: 79 → 90 за полгода; Карасёв 26: 79 → 83 за 10 месяцев; с 29 лет роста нет.
Потолок сам по себе не обещание: решительность и трудолюбие двигают долю вверх или вниз."""
import json
from collections import Counter
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402
import scout as SC           # noqa: E402
import willing as W          # noqa: E402

OUT = HERE.parent / "data" / "prospects.json"
# 01.12.2010: сверка с нашими же игроками (2 092 пары снимков через год, data/probe/growth_check.py): в 19–22 года обещали на 2–3 уровня в год
# больше, чем выходило (было 0,40), до 18 — на 3 меньше (было 0,24)
RATE = ((20, 0.28), (22, 0.32), (24, 0.25), (28, 0.15), (99, 0.0))       # возраст до → доля разрыва за год
MAX_YEAR, YEARS = 22, 3
AGE, PA_MIN, CA_MIN, MAX_USD = 20, 135, 40, 40000
# 12.06.2011 (probe/young_gap.py): 21–23 года с большим потолком не искал никто — «на вырост» до 20 лет, «в основу» нужен прирост почти сразу. Хассан
# (DL, 23, 142/173, просит $2,8 тыс. в месяц, клуб — $132 тыс.) через три года стоит ≈$1 млн. С 21 года берём только будущих звёзд
STAR_AGE, CA_MAX = 23, 200     # 21.02.2013: было 150 — вратарь 158/187 (23 года, клуб хочет $46 тыс.) не попадал ни сюда, ни в «основу»
READY, READY_SHARE = 130, 0.5      # уже сильного легко продать и сразу — на него можно половину свободных денег, а не треть
BUDGET_SHARE, STAR_PA = 0.33, 170                   # 18.12.2026: цена таланта — до трети трансферного бюджета; от 170 — будущая звезда
EVERY, PER_YEAR, PER_RUN = 2, 16, 3          # 18.12.2026 (пользователь): было раз в 5 дней, 8 в год, 2 за раз
LINE = {"DL": "фланг защиты", "DR": "фланг защиты", "ML": "фланг", "MR": "фланг", "DMC": "MC", "AMC": "MC"}
PER_LINE = {"GK": 2, "фланг защиты": 4, "фланг": 4}      # остальные линии — 5


def future(ca, pa, age, mind=0.0, years=YEARS):
    """Уровень через years лет у нас. mind — прибавка характера в год (character.growth). 18.04.2007: раньше рост умножали на решительность и
    трудолюбие (0,6–1,3) — по 38 593 молодым игрокам они рост не ускоряют совсем."""
    for y in range(years):
        rate = next(r for a, r in RATE if age + y <= a)
        ca = min(pa, ca + min(MAX_YEAR, (pa - ca) * rate) + (mind if pa > ca else 0))
    return round(ca)


# Оценка игры ($) по уровню в клубах репутации 2500–3500, как наш (data/probe/value_curve.py, 06.03.2010, медианы, 8 040 игроков)
VALUE = ((95, 6965), (105, 11921), (115, 26704), (125, 70129), (135, 133846), (145, 383207), (155, 815801))
VALUE_SHARE = 0.5           # на талант — не больше половины того, что он будет стоить через YEARS лет (вырасти и продаться он может и не успеть)


def value_at(level):
    """Сколько будет стоить игрок такого уровня у клуба вроде нашего, $."""
    import math
    pts = VALUE
    a, b = (pts[0], pts[1]) if level <= pts[0][0] else (pts[-2], pts[-1])
    for lo, hi in zip(pts, pts[1:]):
        if lo[0] <= level <= hi[0]:
            a, b = lo, hi
            break
    return round(math.exp(math.log(a[1]) + (math.log(b[1]) - math.log(a[1])) * (level - a[0]) / (b[0] - a[0])))


def worth_later(x):
    """Цена таланта через YEARS лет, $: по матрице рынка (price_matrix) — с учётом потолка и возраста; нет похожих — по кривой уровня.
    16.02.2013: кривая 2010 года видела только уровень: 130/180 в 18 лет — $97 тыс., на рынке такие $260 тыс.; 161/183 в 24 — $1,28 млн против $807 тыс."""
    try:
        gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
        t = __import__("price_matrix").tag({"name": x.get("name"), "ca": x["in3"], "pa": max(x.get("pa") or 0, x["in3"]), "age": (x.get("age") or 20) + YEARS, "role": x.get("role")}, gd)
    except Exception:
        t = None
    return t or value_at(x["in3"])


def resale_wage(x, usd=0):
    """Сколько зарплаты в месяц вернёт продажа через YEARS лет сверх цены покупки. 16.02.2013: Ахмед Сами (FC, 21, 118/183) свободен и согласен за $7 600,
    потолок был $6 725 — и мы не звали того, кто через три года стоит $807 тыс.; у взрослых так считает market.resale."""
    import market as K
    import transfers as T
    return max(0, round((K.RESALE_SHARE * worth_later(x) - T.real(usd)) / (12 * YEARS)))


def fee_cap(x, wage=0, val=0):
    """Потолок ставки клубу за талант. 06.03.2010: за февраль Силла, Пири и Медрано обошлись в ≈$550 тыс. при плане $97 тыс.: потолком была
    треть свободных денег, кем бы игрок ни был, а оценка игрока в клубе втрое ниже запроса клуба. Теперь: цена на деле (transfers.real)
    + зарплата за YEARS лет ≤ VALUE_SHARE будущей стоимости, и по-прежнему не больше трети свободного.
    24.12.2026: или столько, сколько он принесёт на поле (val — польза основе, transfers.brings), как у покупок в основу."""
    import transfers as T
    worth = VALUE_SHARE * worth_later(x) - 12 * YEARS * (wage or 0)
    if val > 0:
        worth = max(worth, T.brings(x["uid"], val) - 12 * len(T.season_gains(x["uid"], val)) * (wage or 0))
    return max(0, round(min(worth, (READY_SHARE if (x.get("ca") or 0) >= READY else 0.33) * T.spendable()) / T.real()))


def awaited(sent, sq, today):
    """Позиции, на которые уже позвали игрока в основу и ждём ответа: второй на то же место пользы основе не принесёт."""
    import datetime
    import market as K
    here = {p["name"] for p in sq}
    return {v.get("role") for v in sent.values() if v.get("market") and v.get("sent") and not v.get("over") and v["name"] not in here
            and 0 <= (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(v["date"])).days <= K.COMING_DAYS}


def grown(p, years):
    """Игрок через years лет у нас: уровень и сила в ролях подросли по future (после тридцати — спад)."""
    ca, pa, age = max(1, p.get("ca") or 1), p.get("pa") or 0, p.get("age") or 25
    lv = max(1, future(ca, max(pa, ca), age, __import__("character").growth(p["ptr"]) if p.get("ptr") else 0.0, years=years) - FADE * sum(age + y >= 30 for y in range(years)))
    s = {r: v * lv / ca for r, v in (p.get("scores_ca") or {r: R.ca_score(p, r) for r in R.ROLE_POS}).items()}
    return {**p, "ca": lv, "age": age + years, "scores_ca": s, "scores": dict(s), "best": max(s.values()), "best_role": max(s, key=s.get)}


FUTURE, FADE = 0.5, 4      # цена пункта силы через три года против пункта сейчас; сколько уровня в год теряют после тридцати (growth_world: −2,2 за полгода)


def long_value(uid, sq=None, gd=None, deep=False):
    """Польза игрока: прирост основы сейчас + половина того, что он добавит через три года. 03.04.2008: за одно место под потолком спорили Демидчик (30 лет, 121/132:
    +0,8 сейчас, дальше спад) и Виса (19 лет, 115/159: +0,7 сейчас и +4,1 через три года) — взяли Демидчика, потому что «в основу» шли раньше «на вырост»
    (пользователь). → {now, later, value} или None"""
    if sq is None:
        gd, sq = R.squad(reserves=True)
    pv = SC.by_uid(int(uid))
    if not pv:
        return None
    p = R.ES.read_player(pv, gd)
    ca, pa = struct.unpack("<hh", M.mem(pv + 0x14, 4))
    p.update(ca=ca, pa=pa)                            # ca_score берёт уровень отсюда
    age = p.get("age") or 25
    then = future(ca, pa, age) - FADE * sum(age + y >= 30 for y in range(YEARS))
    sq = [q for q in sq if q["ptr"] != pv]

    def gain(level, sq):
        k = level / max(1, ca)
        s = {r: R.ca_score(p, r) * k for r in R.ROLE_POS}
        return (W.depth_gain if deep else W.team_gain)(sq, {**p, "ptr": pv, "ca": level, "pa": pa, "scores_ca": s, "scores": dict(s), "best": max(s.values()), "best_role": max(s, key=s.get), "injured": False})
    now, later = gain(ca, sq), gain(then, [grown(q, YEARS) for q in sq])      # 01.12.2010: через три года вырастут и наши — сравнивали с нынешними
    return {"now": now, "later": later, "value": round(now + FUTURE * max(0, later - now), 2)}


def find(top=30):
    M.attach()
    gd, sq = R.squad(mode="fast", reserves=True)
    mine = {p["ptr"] for p in sq}
    free = SC.free_or_leaving()
    cand = []
    try:                                                  # 18.12.2026 (пользователь
        import transfers as T                             # за такого не жалко трети трансферного бюджета
        # 12.06.2011: бюджет совета $341 тыс. → искали до $112 тыс., хотя недостающее совет выделяет (transfers.allow), а потолок ставки каждому — fee_cap
        hold = T.fees_hold()
        top_usd = max(MAX_USD, int(BUDGET_SHARE * T.budget_usd()[0]), int(READY_SHARE * T.spendable() / T.real()))
    except Exception:
        top_usd, hold = MAX_USD, True
    for pv in SC.all_players():
        ca, pa = struct.unpack("<hh", M.mem(pv + 0x14, 4))
        if pv in mine or pa < PA_MIN or not CA_MIN <= ca <= CA_MAX or not W.sane(pv):
            continue
        try:
            p = R.ES.read_player(pv, gd)
        except Exception:
            continue
        if not 15 <= (p.get("age") or 99) <= (STAR_AGE if pa >= STAR_PA else AGE):
            continue
        usd = round(struct.unpack("<i", M.mem(pv + 0x24, 4))[0] * 1.9)
        if pv not in free and (hold or usd > top_usd):
            continue
        mind = __import__("character").growth(pv)
        p.update(ca=ca, pa=pa)
        cand.append((pv, p, usd, mind, future(ca, pa, p["age"], mind)))
    cand.sort(key=lambda c: -c[4])
    cand = cand[:1200]
    marks = []
    for k in range(0, len(cand), 200):
        marks += W.ask([c[0] for c in cand[k:k + 200]])
    out = []
    for (pv, p, usd, mind, f), i in zip(cand, marks):
        if i is None or i < W.MIN_INTEREST:
            continue
        s = {r: R.ca_score(p, r) for r in R.ROLE_POS}
        try:
            nation = M.fm_string(M.u32(pv + 0x128) + 0x20)
        except Exception:
            nation = None
        out.append({"name": p["name"], "uid": struct.unpack("<i", M.mem(pv + 0xEC, 4))[0], "age": p["age"], "nation": nation, "role": max(s, key=s.get), "ca": p["ca"], "pa": p["pa"],
                    "mind": mind, "in3": f, "usd": 0 if pv in free else usd, "free": pv in free, "interest": i})
    # белорус при равном прогнозе ценнее: нужна сильная сборная
    for x in out:                                     # 18.12.2026: уровень к 28 годам по нашей модели роста — им и меряем «звезду»
        x["peak"] = future(x["ca"], x["pa"], x["age"], x.get("mind") or 0.0, years=max(1, PEAK_AGE - (x.get("age") or PEAK_AGE)))
    # звезда (к 28 у нас ≥ STAR_PA − 10) идёт первой: держим, растим, потом продаём дорого; дальше — как раньше
    out.sort(key=lambda x: -(x["in3"] + 0.6 * max(0, x["peak"] - (STAR_PA - 10)) + (8 if x["nation"] == R.HOME_NATION else 0) - x["usd"] / 20000))
    res = {"date": gd, "checked": len(cand), "agree": len(out), "list": out[:top]}
    __import__("safe_json").dump(res, OUT)
    return res


def future_star(x):
    """Звезда на вырост: потолок от STAR_PA и к 28 годам у нас от STAR_PA − 10. 17.02.2011: «через три года на 15 выше одиннадцатого» — это уже 152,
    и свободные Абдуллахи (17, 79/187), Мукила (20, 88/176), Аль-Шаммари (18, 85/177) отсеивались молча, хотя согласны и стоят одну зарплату.
    Растут и в дубле (growth_min.py), а с 17 лет за три года становятся воспитанниками клуба для заявки УЕФА."""
    return x["pa"] >= STAR_PA and x["peak"] >= STAR_PA - 10


def pays_off(x, wage):
    """Свободный талант окупит зарплату за YEARS лет? (У несвободных то же считает fee_cap.)"""
    return VALUE_SHARE * worth_later(x) >= 12 * YEARS * (wage or 0)


BETTER, OVER_LINE = 1.5, 2         # на столько баллов силы в роли к 28 годам новичок лучше слабейшего своего; сверх PER_LINE — не больше стольких


def peak_score(p, role):
    """Сила в роли к 28 годам: нынешняя × рост уровня (вратарь Гыржоабэ 126/176 по навыкам хуже наших, хотя потолок выше)."""
    ca = max(1, p.get("ca") or 1)
    now = (p.get("scores_ca") or {}).get(role) or R.ca_score(p, role)
    return now * future(ca, p["pa"], p.get("age") or 20, __import__("character").growth(p["ptr"]), years=max(1, PEAK_AGE - (p.get("age") or 20))) / ca


def better(x, ours):
    """07.02.2010: бюджет зарплат вырос до $100 тыс., а Пири (DL 121/177), Монтейро (DMC 101/185), Мейтленд (FC 100/177) отброшены: «своих молодых
    хватает». Место в линии занято — берём, если к 28 годам он заметно сильнее слабейшего из наших (тот уйдёт в аренду или на продажу). → имя слабейшего"""
    if not ours:
        return None
    pv = SC.by_uid(int(x["uid"]))
    q = R.ES.read_player(pv, R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
    q.update(ca=x["ca"], pa=x["pa"], ptr=pv)
    best = lambda p: peak_score(p, max(p["scores_ca"], key=p["scores_ca"].get))
    weak = min(ours, key=best)
    return weak["name"] if peak_score(q, x["role"]) >= best(weak) + BETTER else None


PEAK_AGE, TALENT_SHARE = 28, 0.5
WAGE_CURVE = ((80, 700), (90, 1500), (100, 2800), (110, 4400), (120, 5800), (130, 7400), (150, 10000), (170, 13000))   # Беларусь, $/мес


def market_wage(level):
    """Медианная зарплата в нашей лиге за уровень level (линейно между точками выборки 18.12.2026, выше — по последнему шагу)."""
    pts = WAGE_CURVE
    if level <= pts[0][0]:
        return pts[0][1]
    for (a, wa), (b, wb) in zip(pts, pts[1:]):
        if level <= b:
            return wa + (wb - wa) * (level - a) / (b - a)
    (a, wa), (b, wb) = pts[-2], pts[-1]
    return wb + (wb - wa) * (level - b) / (b - a)


def run(send=True):
    import datetime
    import fmapi
    import money_plan
    import transfers as T
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    today = datetime.date.fromisoformat(gd)
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    age = lambda v: (today - datetime.date.fromisoformat(v["date"])).days
    mine = [v for v in sent.values() if v.get("prospect") and 0 <= age(v) < 365]
    if any(age(v) < EVERY and v.get("sent") and not v.get("over") for v in mine) or sum(bool(v.get("sent")) and not v.get("over") for v in mine) >= PER_YEAR:
        return []
    _, sq = R.squad(mode="fast")
    need = sorted((p["ca"] for p in sq), reverse=True)[10]               # уровень одиннадцатого сейчас
    done = []
    # 06.03.2009: за десять дней позваны три вратаря по 19 лет (Диаките, Чернуруков, Сускович) при Шемене и Симовиче: в дубле играет один,
    # без игры талант не растёт. На линию — не больше PER_LINE молодых с большим потолком, считая уже позванных
    line = lambda role: LINE.get(role, role)
    young = Counter(line(max(p["scores_ca"], key=p["scores_ca"].get)) for p in R.squad(mode="fast", reserves=True)[1] if (p.get("age") or 99) <= 21 and p["pa"] >= 140)
    everyone = R.squad(mode="fast", reserves=True)[1]
    here = {p["name"] for p in everyone}
    wait_for = awaited(sent, everyone, gd)
    lined = lambda ln: [p for p in everyone if (p.get("age") or 99) <= 21 and p["pa"] >= 140 and line(max(p["scores_ca"], key=p["scores_ca"].get)) == ln]
    young.update(line(v.get("role")) for v in mine if v.get("sent") and v.get("role") and v["name"] not in here and age(v) <= 30)
    hold = __import__("market").reserve() if send else 0      # 15.01.2009: сначала усиление основы, на вырост — из остатка
    # 15.12.2009: первые шесть мест списка занимали те, кого сейчас не взять (два вратаря при полной линии, цена, предел зарплаты), и до
    # остальных 24 очередь не доходила никогда → идём по всему списку, пока не наберём PER_RUN; пишем в журнал только о первых шести
    # до пересчёта бюджета зарплат (14 февраля) — только первые шесть: сильнейшим мешает лишь предел, который тогда вырастет, места держим им
    try:
        import wage_year
        early = wage_year.pending(wage_year.finance(), today)
    except Exception:
        early = False
    for k, x in enumerate(find()["list"][:6 if early else None]):
        if not __import__("info_box").allowed(x["age"], x["nation"]) or T.too_dear(x["uid"], T.free_room(sent)) or x["in3"] < need + 15 and not future_star(x) or (str(x["uid"]) in sent and 0 <= age(sent[str(x["uid"])]) < (7 if sent[str(x["uid"])].get("sent") is None else T.AGAIN)):      # не позвали из-за цены — снова через неделю: деньги меняются
            continue
        full = PER_LINE.get(line(x["role"]), 5)
        if young[line(x["role"])] >= full and not (young[line(x["role"])] < full + OVER_LINE and better(x, lined(line(x["role"])))):
            if k < 6:
                fmapi.log({"type": "review", "text": f"На вырост: {x['name']} ({x['age']}, {x['ca']}/{x['pa']}) — своих молодых на этом месте хватает", "detail": f"{x['role']}: {young[line(x['role'])]}"})
            continue
        # 10.07.2007: Сандерса (19, DL 86/154) взяли на последние $580 — места под полные контракты Карчаве и Шемене (контракт до 30.11.2007) не стало
        if send and T.expect(x["uid"], 3.5) > T.open_room(sent) - __import__("contracts").star_reserve():
            fmapi.log({"type": "review", "text": f"На вырост: {x['name']} ({x['age']}, {x['ca']}/{x['pa']}) — место держим под полные контракты своих", "detail": "contracts.star_reserve"})
            continue
        if send and hold and T.expect(x["uid"], 3.5) > T.open_room(sent) - __import__("contracts").star_reserve() - hold:
            fmapi.log({"type": "review", "text": f"На вырост: {x['name']} ({x['age']}, {x['ca']}/{x['pa']}) — место держим под усиление основы", "detail": f"market.reserve ${hold:,} в месяц"})
            continue
        if send and not T.fits(x["uid"], sent, x["name"], 3.5):
            fmapi.log({"type": "review", "text": f"На вырост: {x['name']} ({x['age']}, {x['ca']}/{x['pa']}) — нет места в фонде зарплат",
                       "detail": "освободит обмен лишних (swap_wages) или новый потолок совета"})
            continue
        usd = 0 if x["free"] else T.bid(x["usd"])
        if not money_plan.can_spend(gain=2, cost_usd=usd) or (usd and not T.allow(usd)):
            continue
        idle = __import__("value_audit").not_needed(x["uid"])      # 31.12.2010: Потапов — своих на его месте сильнее на все четыре года
        if idle:
            if k < 6:
                fmapi.log({"type": "review", "text": f"На вырост: {x['name']} ({x['age']}, {x['ca']}/{x['pa']}) — составу не пригодится", "detail": idle})
            continue
        why = (f"На вырост: {x['role']} {x['name']} ({x['age']}, {x['nation']}) — сейчас {x['ca']}, потолок {x['pa']}, через 3 года у нас около {x['in3']}; "
               + ("свободен" if x["free"] else f"${usd:,}"))
        # 18.12.2026, пользователь — потолки талантов были из ставки ($0 → 0,38,
        # Кастильо: клуб просит $55 000 при потолке $25 000) и зарплата всем до $1 500 (Селайя просил $1 900 — отозвали).
        # Теперь оба — по ценности сейчас и через три года (long_value), одинаково при предложении и при ответе
        try:
            val = (long_value(x["uid"]) or {}).get("value") or 0
        except Exception:
            val = 0
        import market as K
        # 18.12.2026, пользователь
        # — пол по потенциалу: $50 в месяц за каждый пункт выше 140 (154 → $2 200, 163 → $2 650); место в фонде проверяет T.fits
        # пользователь → не PA, а уровень к 28 годам по нашей модели роста (future: доля разрыва по возрасту, не больше 18 в год, характер)
        peak = future(x["ca"], x["pa"], x["age"], x.get("mind") or 0.0, years=max(1, PEAK_AGE - (x.get("age") or PEAK_AGE)))
        # 18.12.2026, пользователь. Выборка 8 253 контрактов
        # из памяти (data/probe/wages_sample.json): Беларусь, уровень 80–100 — медиана $1 494, 100–120 — $4 392; мир 120–140 —
        # $11 636; молодые до 21 с потенциалом 150–170 — медиана ~$1 900, четверть просит $4 200–9 300. Потолок таланту — половина
        # рыночной зарплаты уровня, до которого он дорастёт у нас (market_wage), но не меньше прежних правил
        top_wage = max(1500, round(K.WAGE_BASE + K.WAGE_GAIN * val), round(TALENT_SHARE * market_wage(peak)), resale_wage(x, usd))
        # 24.12.2026 (20.02.2014): фонд $1,94 млн, платим $232 тыс., а Кудрявцеву (DL, 22, 157/179, польза 1,3) отказали: просит $9,6 тыс. при потолке
        # $6,7 тыс. Половина рынка БЕЛОРУССКОЙ лиги — это $5–7 тыс., а клубы нашей репутации (3400–4600) платят уровню 150–160 ≈$24 тыс. (probe/wcurve.py).
        # Теперь, как у покупок в основу (market.wage_cap), — не меньше того, что игрок окупает на поле
        gives = 0 if x.get("role") in wait_for else val
        if gives > 0:
            top_wage = max(top_wage, round(K.wage_cap({**x, "usd": usd, "team_gain": gives})))
        try:                                              # заранее: попросит больше потолка — не зовём (иначе потом отзыв)
            import scout as SC
            import wage_ask
            guess = wage_ask.ask(SC.by_uid(x["uid"])) or 0
        except Exception:
            guess = 0
        if guess > top_wage * 1.05:
            fmapi.log({"type": "review", "text": f"На вырост: {x['name']} — не зовём, попросит около ${guess:,} в месяц",
                       "detail": f"ценность {val}, для нас стоит до ${top_wage:,}"})
            continue
        if x["free"] and x["in3"] < need + 15 and not pays_off(x, guess):
            fmapi.log({"type": "review", "text": f"На вырост: {x['name']} ({x['age']}, {x['ca']}/{x['pa']}) — зарплата не окупится",
                       "detail": f"${guess:,} в месяц; через {YEARS} года уровень {x['in3']}, цена ≈${worth_later(x):,}"})
            continue
        cap = None
        if not x["free"]:
            cap, want = fee_cap(x, guess, gives), T.club_price_usd(x["uid"])
            if (usd if want is None else want) > cap:
                fmapi.log({"type": "review", "text": f"На вырост: {x['name']} ({x['age']}, {x['ca']}/{x['pa']}) — дорого для своего будущего",
                           "detail": f"клуб хочет ~${usd if want is None else want:,}, потолок ${cap:,}: через {YEARS} года уровень {x['in3']}, цена ≈${worth_later(x):,}, зарплата ${guess:,}"})
                continue
            cap, usd = max(cap, 1000), min(usd, max(cap, 1000))
        r = T.approach(x, usd, send, why, years=__import__("contracts").term(x.get("age"), x.get("pa"), uid=x["uid"]), max_wage=top_wage, up_to=cap)
        if r.get("over_budget"):                          # не хватило места в зарплатах — это не отказ, вернёмся
            fmapi.log({"type": "review", "text": f"На вырост: {x['name']} — пока не берём", "detail": str(r["error"])[:200]})
            continue
        sent[str(x["uid"])] = {"name": x["name"], "date": gd, "usd": r.get("usd") or usd, "gain": round(max(val, max(2 * usd, 6000) / (T.PER_GAIN * T.wealth())), 2), "sent": r.get("sent"),
                               "error": r.get("error"), "role": x.get("role"), "prospect": True, "max_wage": top_wage, "free": x["free"], "fee_cap": cap}
        T.save_sent(sent)
        if r.get("sent"):
            done.append(x["name"])
            young[line(x["role"])] += 1               # за один проход — не больше места в линии
            if len(done) >= PER_RUN:
                break
            continue
        fmapi.log({"type": "review" if r.get("skipped") else "alert", "text": f"На вырост: {x['name']} — предложение не ушло", "detail": str(r)[:250]})
    return done


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["run"]:
        print(run())
    else:
        r = find()
        print(r["date"], "проверено", r["checked"], "согласны", r["agree"], "| 50/200 в 17 лет →", future(50, 200, 17), "за 3 года,", future(50, 200, 17, years=6), "за 6")
        for x in r["list"][:18]:
            print(f"{x['name']:28}{x['age']} {x['nation'] or '—':16}{x['role']:4} {x['ca']}/{x['pa']} через 3 года {x['in3']}  ${x['usd']:,}")
