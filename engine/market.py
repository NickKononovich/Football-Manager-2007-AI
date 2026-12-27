"""Усиление слабых позиций со всего мира (17.04.2007: «подходят 39, предложений 0» — дырой считалось отставание от 1,5, а у нас пять позиций по 1,1–1,4).
  python market.py      → data/market.json: слабые позиции и кто согласен
  python market.py run  → предложения лучшим (не больше PER_RUN за раз, PER_WINDOW за 120 дней)

Цель — не середина лиги, а на полпути от середины к лучшему клубу: хотим быть первыми. Легионеры наравне (мод M11), при равной пользе — белорус: нужна сборная.
Берём, только если сила основы растёт на GAIN и больше; цена — до MAX_USD, зарплата — по правилам contracts/wage_rule."""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402
import scout as SC           # noqa: E402
import willing as W          # noqa: E402

OUT = HERE.parent / "data" / "market.json"
TOP, WEAK, GAIN, AGE, MAX_USD = 11, 0.8, 0.9, (18, 30), 60000      # 18.12.2026 (пользователь): было 4 позиции — MC (2,2) выпадал
import abilities as AB    # noqa: E402  (21.12.2026)
LONG_SHOT_W = 0.0         # 21.12.2026: надбавку FC за удар издали сняли (пользователь)
YEAR = 365                 # кого через столько дней не будет — не считаем в составе следующего года
COMING_DAYS = 21          # контракт предложен, ответа нет — позицию держим не дольше
PER_RUN, PER_WINDOW, WINDOW, WAIT = 3, 12, 120, 12        # 18.12.2026 (пользователь): было 2 за раз и 6 за окно
HOLE, JUMP = 2.0, 0.2
WAGE_BASE, WAGE_GAIN = 900, 800           # потолок зарплаты, $ в месяц: 900 + 800 за пункт прироста основы (+2,1 → $2 580)
# 18.12.2026 (пользователь): XI 23,3 года,
# психология 11–14. В оценку кандидата — физика и психология относительно 12 (средний уровень), по PHYS_W и MIND_W за пункт
# 19.12.2026 (пользователь): по 52 365 игрокам чужих матчей (attr_effect.json) оценку двигают голова и техника,
# из физики — скорость и ускорение (код игры: время рывка = 200 − 2,5 × (скорость + 10)); сила и прыжок — мало. Физика = скорость,
# ускорение и выносливость; вес психологии выше физики
# 19.12.2026 (пользователь): по тем же
# данным баланс двигает оценку не меньше выносливости (+0,05–0,06 за 5 пунктов у всех линий) → в физику и он
PHYS = ("Pace", "Acceleration", "Stamina", "Balance")
MIND = ("Decisions", "Composure", "Concentration", "Positioning", "Anticipation", "Teamwork", "WorkRate", "Determination",
        "Consistency", "ImportantMatches")              # скрытые: стабильность и «важные матчи» — для Лиги чемпионов (пользователь)
PHYS_W, MIND_W = 0.08, 0.15
# 22.12.2026 (пользователь): по формулам движка предвидение весит в ролях
# 8–12 % (перехват, опека/позиция, выбор решения, открывание). Сверх этого в силе роли — прибавка к ценности кандидата за каждый пункт
# выше 12: ANTICIP_K × вес в роли (DC 0,125 × 5 пунктов × 0,5 = +0,31)
ANTICIP_K = 0.5


def _role_w(role, attr):
    try:
        import role_weights
        return (role_weights.weights().get(role) or {}).get(attr, 0.0)
    except Exception:
        return 0.0
# 19.12.2026 — почерк клуба (пользователь): небольшая надбавка к выбору, не перекрывает
# силу и данные. Пас — всем полевым, завершение — нападающим, оборона — защитникам и опорным, сила/баланс — всем полевым
STYLE_W = 0.05
PASS = ("Passing", "FirstTouch", "Technique", "Creativity")
FINISH = ("Finishing", "Composure", "OffTheBall")
DEFEND = ("Tackling", "Marking", "Positioning", "Heading")
POWER = ("Strength", "Balance", "Stamina")


def style(p, role):
    """Надбавка «почерк клуба»: среднее нужных навыков против 12, по роли."""
    if role == "GK":
        return 0.0
    keys = PASS + POWER + (FINISH if role in ("FC", "AMC") else DEFEND if role in ("DC", "DR", "DL", "DMC") else ())
    return STYLE_W * (_avg(p, keys) - 12)


def _avg(p, keys):
    v = [p["attrs"].get(k) or (p.get("hidden") or {}).get(k) for k in keys if p["attrs"].get(k) or (p.get("hidden") or {}).get(k)]
    return round(sum(v) / len(v), 1) if v else 12.0


body = lambda p: _avg(p, PHYS)
head = lambda p: _avg(p, MIND)
MARKET_SHARE = 0.8                         # 18.12.2026: и не меньше 80 % рыночной зарплаты его уровня (prospects.WAGE_CURVE)


def wage_cap(x):
    """Потолок зарплаты новичка: рынок его уровня (market_cap_), но не ниже того, что игрок окупает. 19.12.2012: Бернардеса (MC 156, 23 года, +0,7) отдавали
    даром, просил $23 469, а потолок $16 525 — не позвали; Тольба (MC, 21, 146/188) — $22 511 при $15 207. На счету $13 млн, в фонде свободно $230 тыс.
    Он принесёт transfers.brings минус цена клубу → столько можно отдать зарплатой за сезоны у нас"""
    cap = market_cap_(x)
    if not x.get("uid") or (x.get("team_gain") or 0) <= 0:
        return cap
    if (x.get("ca") or 0) >= 150:                     # 29.06.2013 (пользователь): лучшему в мире на своём месте платим, сколько просит
        import world
        cap = max(cap, world.pay_limit(x["uid"]) or 0)
    try:
        import transfers as T
        fee = 0 if x.get("free") else T.real(max(T.club_price_usd(x["uid"]) or 0, x.get("usd") or 0))
        # 16.04.2014: Кудрявцев просил $9 606 при потолке $9 080 — лежащие деньги (transfers.idle_worth) входили только в цену клубу. Бюджет сделки один:
        # клубу и зарплатой вместе — не больше пользы; только усилению основы с рынка (idle), таланты — как были
        spare = T.idle_worth(x["team_gain"]) if x.get("idle") else 0
        return max(cap, (T.brings(x["uid"], x["team_gain"]) + spare - fee) / (12 * len(T.season_gains(x["uid"], x["team_gain"]))))
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": f"Потолок зарплаты по пользе не посчитан: {x.get('name')}", "detail": repr(e)[:150]})
        return cap


def market_cap_(x):
    """18.12.2026 (пользователь): Баке (MR, +2,3 к основе) отозвали — просил $5 250,
    а формула 900 + 800 × прибавка давала $2 740 при свободных $8 800. Сильному — по рынку его уровня; место в фонде проверяет T.fits."""
    import prospects as P
    # 20.12.2026: после вылета из ЛЧ (Корона, 31.07.2013) — Умаров (DR 157, основа +1,5, согласен) попросил $16 000 при потолке $8 840.
    # Явное усиление основы (≥ KEY_WAGE_GAIN) — как замена: до REPLACE_WAGE рыночной (пользователь)
    again = (x.get("resale") or 0) / (12 * RESALE_YEARS)      # часть зарплаты вернёт его продажа
    if (x.get("replace") and not str(x["replace"]).startswith("запасной")) or (x.get("team_gain") or 0) >= KEY_WAGE_GAIN:      # запасному — обычный потолок
        return again + max(WAGE_BASE + WAGE_GAIN * (x.get("team_gain") or 0), REPLACE_WAGE * P.market_wage(x.get("ca") or 0))
    return again + max(WAGE_BASE + WAGE_GAIN * (x.get("team_gain") or 0), MARKET_SHARE * P.market_wage(x.get("ca") or 0))


# 04.02.2012 (пользователь): Анише (DR, 23, 148) свободен, согласен, просит $11 900, а потолок был $7 800 — и мы
# не звали игрока с ценником $437 тыс. Из десяти, кого предлагали клубам по ценнику с августа 2011, проданы четверо (Фири, Тамир, Дурдевич, Потапов) → ждём 0,4 ценника
RESALE_SHARE, RESALE_YEARS, RESALE_AGE = 0.4, 2, 26


def resale(x, gd, tag=None):
    """Сколько в среднем вернёт его будущая продажа сверх того, что за него заплатим, $."""
    if (x.get("age") or 99) > RESALE_AGE:
        return 0
    t = tag if tag is not None else __import__("price_matrix").tag({**x, "age": x["age"] + 1}, gd)
    return max(0, round(RESALE_SHARE * (t or 0) - __import__("transfers").real(x.get("usd") or 0)))


KEY_WAGE_GAIN = 1.5
REPLACE_WAGE, REPLACE_DAYS, ROUGH = 1.5, 200, 0.5     # замене уходящего: до 1,5 рыночной з/п; уход в пределах 200 дней; «примерно» — на 0,5 слабее


def _power(pl):
    """Сила основы (сумма по 11 местам), все здоровы — как willing.team_gain."""
    xi, _ = R.pick_442([{**q, "condition": 100.0, "sharp": 100.0, "injured": False} for q in pl])
    return sum(q["scores_ca"][R.SLOTS_442[i]] for i, q in enumerate(xi))


def _cap_now_covers(old, x):
    """20.12.2026: прошлый раз отозвали «дорого: просит $N» (Умаров $16 000 при потолке $8 840), а теперь потолок (wage_cap) покрывает N —
    звать снова, не дожидаясь T.AGAIN (60 дней), пока окно открыто."""
    import re
    m = re.search(r"дорого: просит \$([\d,]+)", old.get("over") or "")
    return bool(m) and wage_cap(x) * __import__("contracts").DEAL_ASK >= int(m[1].replace(",", ""))      # как у T.approach: доводим до ×DEAL_ASK


def leaving(sq, today, days=None):
    """20.12.2026 (пользователь): основные, кто отказался
    продлевать (contracts_sent: refused) и чей контракт кончается в пределах REPLACE_DAYS → {имя: (роль, сила в роли)}."""
    import datetime
    import contracts as C
    sent, cons, out = C._sent(), C.our_contracts(), {}
    try:                                              # 01.02.2011: отказ знаем заранее (outgrown), окно контракта ради него не открываем
        no = __import__("outgrown").refusers(today)
    except Exception:
        no = set()
    for p in sq:
        # 20.12.2026: отказ продлить пишется и под «имя» (offer_full_time: Али, Хаке, Пхонгсура), и под «имя / прибавка» (Мвамба) —
        # смотрели только второе, уходящими видели одного из четырёх
        refused = p["name"] in no or any(((sent.get(k) or {}).get("result") or {}).get("refused") for k in (p["name"], p["name"] + " / прибавка"))
        end = (cons.get(p["name"]) or {}).get("end")
        if refused and end and 0 <= (datetime.date.fromisoformat(end) - datetime.date.fromisoformat(today)).days <= (days or REPLACE_DAYS):
            role = p.get("best_role") or max(R.ROLE_POS, key=lambda k: R.ca_score(p, k))
            out[p["name"]] = (role, R.ca_score(p, role))
    return out


def weak(days=10):
    """[(роль, кто, сила, цель, не хватает)] — слабейшие против цели; травмированных считаем здоровыми (next_league)."""
    import datetime
    import next_league as N
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    r = N.fresh(days)
    out = []
    # 12.03.2009: «слабых позиций нет» при 2-й силе в лиге (11,96 против 12,0): цель — середина между средним и лучшим клубом — достигнута, а в
    # Лигу чемпионов идёт только чемпион. Пока основа не первая, цель — лучший на позиции
    try:
        first = (json.load(open(HERE.parent / "data" / "diagnosis.json", encoding="utf-8")).get("me") or {}).get("xi_rank") == 1
    except (OSError, ValueError):
        first = True
    # 08.06.2011: в лиге основа первая, а среди клубов отбора ЛЧ 9-я (14,45 против 16,35 у сильнейшего), но цель «середина между средним и лучшим» уже
    # достигнута → «дыр нет», и летом рынок искал бы только замену уходящим при $2,4 млн на счету. Сравниваем с клубами ЛЧ — первые и там должны быть
    if "Лиги чемпионов" in (r.get("bench") or "") and (r.get("rank") or 99) > 1:
        first = False
    for role, xs in r["positions"].items():
        x = min(xs, key=lambda x: x["us"])
        goal = round((x["middle"] + x["best"]) / 2 if first else x["best"], 1)
        # 19.03.2009: Ортис (DC, 27, 139/139, клуб хочет $2 тыс., +1,9 к основе) попался, лишь когда цель сменилась на уровень отбора ЛЧ, —
        # защита «слабой» не считалась, и на этой позиции не искали вовсе. Пока мы не первые — все позиции, решает прирост основы (GAIN)
        if not first or goal - x["us"] >= WEAK:
            out.append((role, x["who"], x["us"], goal, round(goal - x["us"], 1)))
    return gd, sorted(out, key=lambda t: -t[4])[:TOP]


FULL_GAIN, FREE_GAIN, FREE_ROOM = GAIN, 0.4, 0.25


def set_gain():
    """07.02.2010: фонд зарплат вырос с $45 до $100 тыс., свободно больше половины, а порог +0,9 отсёк Эскобара (DC, 25, 141/143, $12 500, +0,89),
    Галана и Санчеса (MC, +0,5) — «согласны 0 из 237». Порог берёг тесный фонд: свободно FREE_ROOM фонда и больше → FREE_GAIN, тесно → как было."""
    global GAIN
    try:
        import transfers as T
        import transfer_list as TL
        sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
        share = T.open_room(sent) / max(1, TL.budget()[1])
        GAIN = round(FULL_GAIN - (FULL_GAIN - FREE_GAIN) * max(0.0, min(1.0, share / FREE_ROOM)), 2)
    except Exception as e:
        print("market.set_gain:", e)
        GAIN = FULL_GAIN
    return GAIN


DEPTH = {"GK": 2, "DC": 3, "DL": 2, "DR": 2, "MC": 3, "ML": 2, "MR": 2, "FC": 3}   # сколько игроков роли нужно: основные + запасной
DEPTH_GAP = 1.5            # запасной слабее последнего основного больше чем на столько — дыра в глубине


def depth_holes(pl):
    """22.12.2026 (пользователь — 09.04.2016 два центральных защитника травмированы, третьим был
    Молашко 12,8 при основных 14,9): рынок искал только слабейшего в основе, запасных не видел. → {роль: (сила запасного, нужно не меньше)}."""
    out = {}
    for role, n in DEPTH.items():
        xs = sorted((R.ca_score(p, role) for p in pl if R.familiarity(p["position_raw"], role) >= 0.75 and (p.get("age") or 0) >= R.MIN_AGE),
                    reverse=True)
        starters = n - 1
        if len(xs) < starters:
            continue
        last = xs[starters - 1]
        backup = xs[starters] if len(xs) > starters else 0.0
        if backup < last - DEPTH_GAP:
            out[role] = (round(backup, 2), round(last - DEPTH_GAP / 2, 2))
    return out


BACKUP_STEP = 0.3          # кандидат сильнее первого запасного на столько — считаем его прирост


def first_backup(pl):
    """{роль: сила первого запасного} — следующего за теми, кто играет на этом месте в основе."""
    out = {}
    for role, n in DEPTH.items():
        xs = sorted((R.ca_score(p, role) for p in pl if R.familiarity(p["position_raw"], role) >= 0.75 and (p.get("age") or 0) >= R.MIN_AGE), reverse=True)
        out[role] = xs[n - 1] if len(xs) >= n else 0.0
    return out


USEFUL_TOP = 6             # на каждой роли — столько сильнейших своих; остальные в основу не попадут, а расчёт замедлят


def useful(pl, first=()):
    """Свои, с кем сравнивать новичка: вся основная команда и по USEFUL_TOP сильнейших на каждой роли из дубля. → [игроки]"""
    names = set(first)
    for role in R.ROLE_POS:
        xs = sorted((p for p in pl if R.familiarity(p["position_raw"], role) >= 0.75 and (p.get("age") or 0) >= R.MIN_AGE), key=lambda p: -R.ca_score(p, role))
        names |= {p["name"] for p in xs[:USEFUL_TOP]}
    return [p for p in pl if p["name"] in names]


def arriving(gd, here=()):
    """Кто уже подписал с нами будущий контракт, но ещё не приехал (scout.signed_ahead; начало контракта там — день подписания, у приехавшего записи уже нет). → [игроки]
    24.12.2026 (16.04.2014): Стоянович (DL/DR 160) приедет 01.07, а поиск считал правый край пустым и ставил Кудрявцеву +1,2."""
    import transfers as T
    out = []
    club = R.ES.find_club("FC Baranovichi")
    for u, v in (json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}).items():
        try:
            pv = SC.by_uid(int(u)) if v.get("sent") and not v.get("over") else None
            if not pv or pv in here or not SC.signed_ahead(int(u), club):
                continue
            p = R.ES.read_player(pv, gd)
            p["ca"], p["pa"] = struct.unpack("<hh", M.mem(pv + 0x14, 4))
            s = {r: R.ca_score(p, r) for r in R.ROLE_POS}
            out.append({**p, "ptr": pv, "scores_ca": s, "scores": dict(s), "best": max(s.values()), "best_role": max(s, key=s.get)})
        except Exception as e:
            __import__("fmapi").log({"type": "alert", "text": f"Будущий новичок не прочитан: {v.get('name')}", "detail": repr(e)[:150]})
    return out


def find():
    M.attach()
    set_gain()
    gd, holes = weak()
    _, sq = R.squad(mode="fast")
    _, all_ours = R.squad(mode="fast", reserves=True)
    soon = arriving(gd, {p["ptr"] for p in all_ours})
    all_ours = all_ours + soon
    mine, free = {p["ptr"] for p in all_ours}, SC.free_or_leaving()
    need = {role: us for role, _, us, _, _ in holes}
    try:
        gone = leaving(sq, gd)
    except Exception:
        gone = {}
    # Лето 2012: Тун, Джонсон, Харрис, Флорес и Сингх — пять центральных за два месяца, каждый «основа +0,4…0,65»: купленного отправляли в дубль, а
    # прирост считали по основной команде — и ту же дыру закрывали снова ($26 тыс. в месяц впустую). Сравниваем со всеми своими, и с дублем
    sq = useful(all_ours, {p["name"] for p in sq + soon})
    for n, (role, sc) in gone.items():                # замена уходящему: кандидат «примерно» его уровня проходит порог need + GAIN
        need[role] = min(need.get(role, 99), round(sc - ROUGH - GAIN, 2))
    # 10.02.2012: до 30.11 — 294 дня, и в окне до 6 апреля уходящих не видели: через год «оставались» Токала, Ренатус, Хорнби, Кёртис, Мбома и Хассан.
    # Анише (DR, 23, 148, свободен, согласен) прибавлял 0,2 балла, хотя оба наших DR в ноябре уйдут даром. Кого через год не будет — в расчёт на год не берём
    try:
        gone_year = leaving(sq, gd, YEAR)
    except Exception:
        gone_year = dict(gone)
    for n, (role, sc) in gone_year.items():
        need[role] = min(need.get(role, 99), round(sc - ROUGH - GAIN, 2))
    # 10.10.2012: запасных считали вместе с теми, кто уйдёт 30.11, — дыру увидели бы только после их ухода
    try:
        deep = depth_holes([p for p in all_ours if p["name"] not in gone])
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Рынок: глубина состава не посчитана", "detail": repr(e)[:150]})
        deep = {}
    for role, (bk, want) in deep.items():               # запасной: кандидат не слабее want — проходит фильтр силы
        need[role] = min(need.get(role, 99), round(want - GAIN, 2))
    # 14.05.2014: Немет (MR 161/172, согласен) даёт +1,04 с учётом травм, а этот фильтр сравнивал со здоровой основой (14,8 + GAIN против его 14,9) — до depth_gain
    # он не доходил. Пропускаем всех, кто сильнее первого запасного на его месте; берём ли — решает прирост ниже
    try:
        for role, bk in first_backup([p for p in all_ours if p["name"] not in gone]).items():
            if role in need:
                need[role] = min(need[role], round(bk + BACKUP_STEP - GAIN, 2))
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Рынок: первый запасной не посчитан", "detail": repr(e)[:150]})
    low = min(need.values(), default=99) * 10
    import positions as PO
    cand = []
    try:                                                  # 18.12.2026 (пользователь):
        import transfers as T                             # потолок цены — весь трансферный бюджет, а не $60 000
        # 30.08.2010: на счету $3,99 млн, тратить можно $1,2 млн, а искали до $265 тыс. (бюджет совета): недостающее совет выделит (transfers.allow)
        hold = T.fees_hold()
        top_usd = max(MAX_USD, int(T.budget_usd()[0]), int(T.spendable() / T.real()))
    except Exception:
        top_usd, hold = MAX_USD, True
    for pv in SC.all_players():
        ca, pa = struct.unpack("<hh", M.mem(pv + 0x14, 4))
        if pv in mine or ca < low + 8 or not W.sane(pv) or not (SC.plays(pv, need) or SC.plays(pv, R.ROLE_POS, 0.75)):
            continue
        usd = 0 if pv in free else round(struct.unpack("<i", M.mem(pv + 0x24, 4))[0] * 1.9)
        if usd > top_usd or hold and pv not in free:      # платных сейчас не покупаем — и места в списке свободных они не занимают
            continue
        try:
            p = R.ES.read_player(pv, gd)
        except Exception:
            continue
        if not AGE[0] <= (p.get("age") or 99) <= AGE[1]:
            continue
        p.update(ca=ca, pa=pa)
        s = {r: R.ca_score(p, r) for r in R.ROLE_POS}
        hit = [(round(s[r] - need[r], 1), r) for r in need if R.familiarity(p["position_raw"], r) >= 0.9 and s[r] >= need[r] + GAIN]
        learn = None
        if not hit and (p.get("age") or 99) <= AGE[1]:      # 07.02.2010: место рядом со своим выучит до отбора ЛЧ (positions.grown) — считаем уже выученным
            for r in need:
                q = PO.grown(p, r) if s[r] < need[r] + GAIN else None
                if q and AB.fit(p["attrs"], r)[0]:
                    v = R.ca_score(q, r)
                    if v >= need[r] + GAIN and (learn is None or v - need[r] > learn[0]):
                        learn = (v - need[r], r, q)
            if learn:
                p, hit = learn[2], [(round(learn[0], 1), learn[1])]
                p["learn"] = learn[1]
                s = {r: R.ca_score(p, r) for r in R.ROLE_POS}
        if not hit:
            continue
        try:
            p["nation"] = M.fm_string(M.u32(pv + 0x128) + 0x20)
        except Exception:
            continue
        p.update(scores_ca=s, scores=dict(s), best=max(s.values()), best_role=max(s, key=s.get))
        # 21.12.2026 (пользователь): главное действие
        # позиции ниже (abilities.KEY) — не кандидат
        ok_fit, bad_fit = AB.fit(p["attrs"], max(hit)[1])
        if not ok_fit:
            continue
        cand.append((pv, p, usd, max(hit)))
    import wage_guess as G
    gc, marks = G.coef(), []
    for k in range(0, len(cand), 200):
        marks += W.ask([c[0] for c in cand[k:k + 200]])
    yes = [(c, i) for c, i in zip(cand, marks) if i is not None and i >= W.MIN_INTEREST]
    yes.sort(key=lambda t: -(t[0][3][0] - __import__("transfers").real(t[0][2]) / 25000))
    out = []
    try:                                                  # 06.06.2007: не только уровень — сколько голов даст именно он (верховая и силовая оборона у нас слабее всех)
        import engine_power
        bench = engine_power.Bench()
    except Exception:
        bench = None
    drop, skipped = None, []
    grow = __import__("prospects").grown
    deep_now = [q for q in all_ours if (q.get("age") or 0) >= R.MIN_AGE]
    deep_next = [grow(q, 1) for q in deep_now if q["name"] not in gone_year]
    base_now, base_next = W.depth_power(deep_now), W.depth_power(deep_next)
    _POOL.update(now=deep_now, next=deep_next, cand={})
    point = G.point_usd()                                 # 18.12.2026: цена пункта силы — от богатства клуба (было всегда $25 000)
    for (pv, p, usd, (g, role)), i in yes[:150]:      # 18.12.2026: позиций больше — и кандидатов смотрим больше (было 60)
        # 20.12.2026: 22.06.2013 согласных 5, а в списке 1 — замене уходящего нужен не прирост GAIN к нынешней основе, а вернуть
        # потерю (пользователь). 20.12.2026 (02.06.2014, уходят шестеро): потерю считали за всех разом — один
        # новичок шестерых не закроет, замены не нашлось бы никому. Теперь — по каждому уходящему его роли: основа без НЕГО + кандидат
        # не слабее «его потеря − ROUGH»; из подходящих — самый сильный уходящий
        repl, tg, need_r = None, None, None
        if drop is None:
            drop = {n: round(_power(sq) - _power([q for q in sq if q["name"] != n]), 2) for n in gone}
        for n in sorted((n for n, (r0, _) in gone.items() if r0 == role), key=lambda n: -drop[n]):
            t = W.team_gain([q for q in sq if q["name"] != n], p)
            if t >= max(0.3, drop[n] - ROUGH):
                repl, tg, need_r = n, t, max(0.3, drop[n] - ROUGH)
                break
        if repl is None:
            # 01.12.2010: Монтаньо и Балькасар (MC 143 и 141, 28 и 26 лет, ≈$10 тыс. в месяц) дают основе +0,8 сейчас и 0 через год — их место
            # займут свои молодые. Прирост — средний за год: сейчас и через год, когда выросли и наши, и он сам
            me = {**p, "ptr": pv}
            tg = round((W.depth_gain(deep_now, me, base_now) + W.depth_gain(deep_next, grow(me, 1), base_next)) / 2, 2)
        ok = repl is not None or tg >= GAIN
        if not ok and role in deep and R.ca_score(p, role) >= deep[role][1]:      # закрывает дыру в глубине — берём и без прироста основы
            ok, repl = True, f"запасной {role} (было {deep[role][0]})"
        if not ok:
            skipped.append({"name": p["name"], "role": role, "ca": p["ca"], "team_gain": tg, "replace": None, "need": GAIN})
            continue
        _POOL["cand"][struct.unpack("<i", M.mem(pv + 0xEC, 4))[0]] = {**p, "ptr": pv}
        home = p["nation"] == R.HOME_NATION
        try:                                              # 21.12.2026 (06.08.2014): в нынешнем XI нет игрока этой роли → min() пуст, рынок падал целиком
            goals, points = bench.goals(p, role) if bench else (None, tg)
        except ValueError:
            goals, points = None, tg
        jump = p["attrs"].get("Jumping") or 0             # 09.06.2007 (aerial.py, 19 наших матчей, 1 600 верховых): +1 прыжка = +5,9 ± 0,7 % выигранных верховых, игра головой — 0
        points += JUMP * (jump - 10) if role == "DC" else 0
        out.append({"name": p["name"], "uid": struct.unpack("<i", M.mem(pv + 0xEC, 4))[0], "age": p["age"], "nation": p["nation"], "role": role, "ca": p["ca"], "pa": p["pa"],
                    "gain": g, "team_gain": tg, "idle": True, "replace": repl, "learn": p.get("learn"), "goals": goals, "jumping": jump, "usd": usd, "free": pv in free, "interest": i, "wage": G.guess(pv, gc),
                    "phys": body(p), "mind": head(p),
                    "value": round((tg + points) / 2 + (0.5 if home else 0) + (0.4 if p["age"] <= 24 and p["pa"] >= p["ca"] + 15 else 0) - __import__("transfers").real(usd) / point
                                   + PHYS_W * (body(p) - 12) + MIND_W * (head(p) - 12) + style(p, role)
                                   + (LONG_SHOT_W if role == "FC" and AB.score(p["attrs"], "удар издали") >= AB.CAN + 0.5 else 0)
                                   + ANTICIP_K * _role_w(role, "Anticipation") * ((p["attrs"].get("Anticipation") or 12) - 12), 2)})
    for x in out:
        x["resale"] = resale(x, gd)
    out.sort(key=lambda x: -x["value"])
    # 20.12.2026: 06.04.2013 — 13 кандидатов CA 145+, согласных 0. Чтобы видеть, насколько далеко до них: интерес каждого (порог MIN_INTEREST)
    near = sorted(({"name": c[1]["name"], "ca": c[1]["ca"], "age": c[1].get("age"), "usd": c[2], "role": c[3][1], "gain": c[3][0], "interest": i}
                   for c, i in zip(cand, marks)), key=lambda x: -(x["interest"] if x["interest"] is not None else -10 ** 9))[:15]
    # 21.12.2026 (окно 21.06.2015: слабые DC, DL, FC — а в списке и «почти» только DC): воронка по каждой роли — подходят по силе /
    # согласны / не дают прироста основы / в списке; «не прошедшие» — до 6 на роль, а не первые 20 (их забивал один DC)
    funnel = {r: {"сила": sum(1 for c in cand if c[3][1] == r), "согласны": sum(1 for c, _ in yes if c[3][1] == r),
                  "без прироста": sum(1 for x in skipped if x["role"] == r), "в списке": sum(1 for x in out if x["role"] == r)} for r in need}
    near_r = {r: sorted(({"name": c[1]["name"], "ca": c[1]["ca"], "interest": i} for c, i in zip(cand, marks) if c[3][1] == r),
                        key=lambda x: -(x["interest"] if x["interest"] is not None else -10 ** 9))[:4] for r in need}
    skip_r = [x for r in need for x in [y for y in skipped if y["role"] == r][:6]]
    res = {"date": gd, "leaving": {n: [r, round(v, 2)] for n, (r, v) in gone.items()}, "leaving_year": {n: [r, round(v, 2)] for n, (r, v) in gone_year.items()}, "holes": holes, "checked": len(cand), "agree": len(yes), "list": out, "near": near, "min_interest": W.MIN_INTEREST, "skipped": skip_r, "drop": drop,
           "funnel": funnel, "near_by_role": near_r}
    __import__("safe_json").dump(res, OUT)
    return res


_POOL = {"now": [], "next": [], "cand": {}}         # состав сейчас и через год и кандидаты последнего find — для пересчёта с уже позванными


def gain_with(uid, booked):
    """Прирост кандидата, если придут и те, кого уже зовём (booked — uid): Бат-Эрдэнэ прикрывает оба края, и второй край стоит меньше первого."""
    me, extra = _POOL["cand"].get(uid), [_POOL["cand"][u] for u in booked if u in _POOL["cand"] and u != uid]
    if not me or not extra:
        return None
    grow = __import__("prospects").grown
    return round((W.depth_gain(_POOL["now"] + extra, me) + W.depth_gain(_POOL["next"] + [grow(q, 1) for q in extra], grow(me, 1))) / 2, 2)


RESERVE_DAYS = 30


def reserve():
    """Сколько $ зарплат в месяц держать под усиление основы, пока она не сильнейшая в лиге: по одному согласному и доступному по цене
    игроку на каждую слабую позицию (последний опрос рынка, не старше RESERVE_DAYS, окно открыто). 15.01.2009: в феврале 2008 бюджет вырос
    с $17,6 до $31,1 тыс., и всю прибавку за две недели заняли 9 молодых «на вырост» — основа осталась 4-й по силе, сезон — 3-е место."""
    import datetime
    import search_window
    import transfers as T
    set_gain()
    try:
        today = datetime.date.fromisoformat(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
        d = json.load(open(OUT, encoding="utf-8"))
        me = json.load(open(HERE.parent / "data" / "diagnosis.json", encoding="utf-8")).get("me") or {}
        if not search_window.market_open(today) or (me.get("xi_rank") or 99) <= 1 or not 0 <= (today - datetime.date.fromisoformat(d["date"])).days <= RESERVE_DAYS:
            return 0
    except (OSError, ValueError, KeyError):
        return 0
    here, best = {p["name"] for p in R.squad(mode="fast", reserves=True)[1]}, {}
    for x in sorted(d["list"], key=lambda x: -(x["team_gain"] or 0)):
        if x["role"] in best or x["name"] in here or (x["team_gain"] or 0) < GAIN:
            continue
        want = 0 if x["free"] else T.club_price_usd(x["uid"]) or T.bid(x["usd"])
        if want <= T.price_cap(x["team_gain"], team=True) and (x["wage"] or 0) <= (T.board_cap(uid=x["uid"]) or 0):      # Сицяк: $3 382 при пределе $2 029
            best[x["role"]] = min(x["wage"] or 0, wage_cap(x))
    return round(sum(best.values()))


def run(send=True):
    import datetime
    import contracts as C
    import fmapi
    import money_plan
    import transfers as T
    r = find()
    today = datetime.date.fromisoformat(r["date"])
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    ago = lambda v: (today - datetime.date.fromisoformat(v["date"])).days
    mine = [v for v in sent.values() if v.get("market") and 0 <= ago(v) < WINDOW]
    bad = max((h[4] for h in r["holes"]), default=0) >= HOLE          # дыра от 2 пунктов (DR 8,0 при цели 10,9) — сверх предела окна: он от раздувания зарплат, а не от дыр
    left = (2 if bad else 0) + PER_WINDOW - sum(bool(v.get("sent")) and not v.get("over") for v in mine)
    here = {p["name"] for p in R.squad(mode="fast", reserves=True)[1]}
    coming = lambda v: v["name"] not in here and (v.get("contract") or {}).get("want") and not (v.get("contract") or {}).get("error")      # контракт предложен, ещё не приехал (Сицяк и Моралес — оба MR)
    # 21.12.2026: 28.01 и 05.02.2015 — «FC: уже ждём ответа» ×13: контракт Тамаши (11.01) висел без ответа почти месяц, «coming» держал
    # позицию закрытой. Ждём не дольше COMING_DAYS
    # 21.02.2011: Алас (MC) приехал 20.02, а место ещё 12 дней числилось «ждём ответа» — семеро согласных MC сильнее наших пропущены. Приехал —
    # уже в составе, и слабое место find() считает с ним
    taken = {v.get("role") for v in mine if v.get("sent") and not v.get("over") and v["name"] not in here and (ago(v) <= WAIT or coming(v) and ago(v) <= COMING_DAYS)}          # позицию уже закрываем — ждём ответа
    done, todo, per_run = [], r["list"], PER_RUN
    import transfer_list as TL
    if TL.poor():                                     # 21.10.2006: место в зарплатах тесное → не сильнейшие по очереди, а лучший набор, который влезает
        import wage_guess as G
        room = T.open_room(sent) * 0.97 - __import__("contracts").star_reserve()      # место под полные контракты своих звёзд
        listed = G.with_fee(r["list"], today, G.point_usd())       # 18.03.2007: часть зарплаты — разовой выплатой при подписании
        fit = [x for x in listed if x["role"] not in taken and not T.too_dear(x["uid"], room + x["asks"] - x["wage"])
               and not (sent.get(str(x["uid"])) and 0 <= ago(sent[str(x["uid"])]) < T.AGAIN and not _cap_now_covers(sent[str(x["uid"])], x))]
        empty = T.hole_roles()
        if empty:                                     # 24.07.2007: пустая позиция — в первую очередь
            urgent = [x for x in fit if x["role"] in empty]
            fit = urgent or fit
        todo, per_run = G.best_set(fit, room), 3
        fmapi.log({"type": "review", "text": f"Набор под зарплаты: свободно ${room:,.0f}, выбрано {len(todo)} из {len(fit)}",
                   "detail": "; ".join(f"{x['role']} {x['name']} {x['ca']} (+{x['team_gain']}, ждём ${x['wage']:,})" for x in todo) or "никто не помещается"})
    # 21.12.2026 (25.01.2015: «согласны 14, усилят 14, предложений 0» — без причин): каждый пропуск считаем, причины — в отчёт
    why_not = __import__("collections").Counter()
    booked = {int(u) for u, v in sent.items() if v in mine and v.get("sent") and not v.get("over") and v["name"] not in here}
    for x in todo:
        if len(done) >= min(per_run, left):
            why_not[f"предел окна (осталось {left})"] += 1
            break
        old, cap = sent.get(str(x["uid"])), None
        less = None if x.get("replace") else gain_with(x["uid"], booked)
        if less is not None and less < x["team_gain"]:
            x["team_gain"] = less
            if less < GAIN:
                why_not[f"{x['role']}: с теми, кого зовём, прирост {less}"] += 1
                continue
        if x["role"] in taken:
            why_not[f"{x['role']}: уже ждём ответа"] += 1
            continue
        if old and 0 <= ago(old) < T.AGAIN and not _cap_now_covers(old, x):
            why_not["звали недавно"] += 1
            continue
        if not x["free"] and __import__("euro_pull").wait(x["uid"], x.get("interest"), today):      # свободного уведут за день-два — его не откладываем
            why_not["ждём входа в еврокубок: попросит меньше"] += 1
            continue
        if send and not T.fits(x["uid"], sent, x["name"], 3.5 if x["age"] <= 23 else 2.5):
            why_not["не по зарплате (fits)"] += 1
            continue
        usd = 0 if x["free"] else T.bid(x["usd"])
        if not money_plan.can_spend(gain=x["team_gain"], cost_usd=usd):
            why_not["money_plan: денег до весны"] += 1
            continue
        if usd and not T.allow(usd, x.get("team_gain") or 0):
            why_not["трансферный бюджет (allow)"] += 1
            continue
        why = (f"Усиление: {x['role']} {x['name']} ({x['age']}, {x['nation']}) — уровень {x['ca']}/{x['pa']}, основа +{x['team_gain']}{' (когда выучит место)' if x.get('learn') else ''}, "
               + ("свободен" if x["free"] else f"${usd:,}"))
        if x["free"]:
            try:
                o = C.offer_full_time(x["uid"], years=C.term(x["age"], x.get("pa"), uid=x["uid"]), why=why, good=True, max_wage=wage_cap(x))
            except Exception as e:
                o = {"error": f"{type(e).__name__}: {e}"[:150]}
            res = {"sent": not o.get("error") and not (o.get("sent") or {}).get("error"), "error": o.get("error")}
        else:
            # 21.12.2026 (сорванное: Велес, 21–30.06.2015 — ставка $0 клубу, а игрок попросил $35 500 при нашей цене $14 805): рынок шёл в
            # T.buy напрямую, мимо проверок T.approach (минимум клуба по уровню, прогноз запроса зарплаты против wage_cap и предела совета).
            # Теперь тем же путём, что и остальные покупки; «не зовём» — не ставка и не запись в sent
            cap = wage_cap(x)                         # предел, с которым сделана ставка, — он же и в запись о сделке
            res = T.approach(x, usd, send, why, max_wage=cap)
            if res.get("skipped"):
                why_not[f"{x['role']}: " + str(res.get("error"))[:40]] += 1
                continue
            if res.get("error") == "предложение уже в работе" and not usd:          # пункта «Make An Offer» нет, потому что нет клуба (Пинто) → свободный агент
                try:
                    o = C.offer_full_time(x["uid"], years=C.term(x["age"], x.get("pa"), uid=x["uid"]), why=why, good=True, max_wage=wage_cap(x))
                except Exception as e:
                    o = {"error": f"{type(e).__name__}: {e}"[:150]}
                res = {"sent": not o.get("error") and not (o.get("sent") or {}).get("error"), "error": o.get("error")}
                x["free"] = True
        if x["free"] and (o or {}).get("over_budget"):      # 16.11.2007: предложения не было — не хватило зарплат; когда кто-то уйдёт, вернёмся к нему
            fmapi.log({"type": "decision", "text": f"Покупка: {x['name']} — пока не берём", "detail": str(o["error"])})
            continue
        sent[str(x["uid"])] = {"name": x["name"], "date": r["date"], "usd": res.get("usd") or usd, "role": x["role"], "market": True, "max_wage": round(cap or wage_cap(x)), "sent": bool(res.get("sent")), "error": res.get("error"),
                               "gain": round(max(2 * usd, 4000 * x["team_gain"]) / (T.PER_GAIN * T.wealth()), 2), "team_gain": x["team_gain"], "worth": x.get("worth"), **({"free": True} if x["free"] else {}), **({"learn": x["learn"]} if x.get("learn") else {})}       # 12.05.2007: с пометкой over позиция считалась свободной — звали второго на следующий день
        T.save_sent(sent)
        if res.get("sent"):
            done.append(x["name"])
            taken.add(x["role"])
            booked.add(int(x["uid"]))
        else:
            fmapi.log({"type": "review" if res.get("skipped") or str(res.get("error", "")).startswith("дорого") else "alert", "text": f"Усиление: {x['name']} — предложение не ушло", "detail": str(res)[:250]})
    fmapi.log({"type": "review", "text": f"Рынок: слабые позиции {', '.join(h[0] for h in r['holes']) or 'нет'}; согласны {r['agree']} из {r['checked']}, усилят {len(r['list'])}, предложений {len(done)}",
               "detail": "; ".join(f"{h[0]} {h[1]} {h[2]} при цели {h[3]}" for h in r["holes"])
               + (" | пропуски: " + ", ".join(f"{k} ×{v}" for k, v in why_not.most_common()) if why_not else "")
               + " | по ролям: " + "; ".join(f"{k}: " + ", ".join(f"{a} {b}" for a, b in v.items()) for k, v in (r.get("funnel") or {}).items())})
    if done:
        import fmui as U
        U.open_menu_link("Manager", "Baranovichi Tactics")
    return done


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["run"]:
        print(run())
    else:
        r = find()
        print(r["date"], "слабые:", r["holes"], "| подходят по силе", r["checked"], "согласны", r["agree"])
        for x in r["list"][:20]:
            print(f"{x['name']:26}{x['age']} {x['nation']:16}{x['role']:3} {x['ca']}/{x['pa']} позиции +{x['gain']} основе +{x['team_gain']} {'свободен' if x['free'] else '$' + format(x['usd'], ',')} польза {x['value']}")
