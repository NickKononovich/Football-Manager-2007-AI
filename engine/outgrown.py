"""Переросшие клуб: свои, кто не станет продлевать контракт (01.02.2011).

Продлевает ли игрок, решает та же функция интереса, что и при покупке (0x9960F0, свой клуб): ниже MIN_INTEREST — «not interested in renewing».
13.01.2011: отказывают 14 наших, и ни статус «профи», ни рейтинг лиги этого не меняют (data/probe/renew_levers.py). Раньше об отказе узнавали,
открывая окно контракта: троих в месяц, начиная со звёзд, — и до согласных очередь не доходила. А уходили такие в конце контракта даром.
Правило: кто отказывает, а выручка в MARGIN раз дороже потерянной силы (_point_usd), — на продажу заранее, пока стоит денег. Основу держим до конца контракта:
её вклад в чемпионство и еврокубки дороже. Заявленного на еврокубок — только после последнего матча этапа.

  python engine/outgrown.py → таблица (на паузе: спрашивает игру)"""
import datetime
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

OUT = HERE.parent / "data" / "outgrown.json"
FRESH = 7                    # дней действует опрос
CODES = (-20000, -20001, -20002)      # уже выставлен, юниор без контракта, репутация — не отказ продлевать
TERM_DAYS = 730              # до конца контракта: дальше — цена ещё не падает
GOAL = 2                     # чемпиону до конца отбора ЛЧ игрок основы дороже вдвое: ЛЧ — цель карьеры, а не только деньги (наша оценка)
MARGIN = 3                   # выручка должна быть во столько раз больше цены потерянной силы. 05.03.2011: был предел на всех 0,35 пункта (0,2 %):
                             # Карчава, Иванов и Ортис его выбрали, и Сандерс ($279 тыс., контракт до ноября, потеря 0,26) ушёл бы даром
LAST_YEAR = 365              # дней до конца: потеряем его в любом случае — считаем только оставшиеся месяцы, и начинающих матчи не бережём
HALF_YEAR = 183               # с этого срока до конца контракта оценка игры падает почти вдвое
PER_10, RISK = 1.94, 0.6     # во сколько раз дорожает игрок за 10 пунктов уровня; через год могут и не купить (выставленных покупают одного из четырёх за окно), травмы, застой
OUTGROW = 4750 * 4 + 4       # 0x9960F0 (сравнение с 0x128E): 50×уровень + мировая + две репутации (+0xE, +0x10), делённые на 4, выше 4 750 → игрок
                             # сравнивает этот вес с репутацией клуба, вычет ×10 за пункт. 28.04.2013, probe/world_edge.py: совпало у 33 из 35 до 5 очков
NEAR = 1000                  # столько до порога — «вот-вот перерастёт»: +10 уровня за год — уже 500, сбор сборной — до 200 мировой
LOG = HERE.parent / "data" / "outgrown_log.jsonl"      # запас каждого по опросам: как быстро перерастают
MIN_USD = 50_000             # дешевле — не ради чего ослаблять запас


def _loss(adult, names, years, only=None):
    """{имя: насколько слабее состав без него через years лет}, base — уже без names; only — считать только этих."""
    import prospects as P
    import squad_register as S
    val = {p["name"]: P.grown(p, years)["scores_ca"] if years else p["scores_ca"] for p in adult if p["name"] not in names}
    def power(names):                                 # cover вратарей не считает: первый играет, второй — когда того нет
        g = sorted((val[n].get("GK") or 0 for n in names), reverse=True) + [0, 0]
        return S.cover(names, val) + (1 - S.ABSENT) * g[0] + S.ABSENT * g[1]
    base = power(list(val))
    return {n: base - power([m for m in val if m != n]) for n in val if only is None or n in only}


def _point_usd():
    """Сколько $ стоит пункт силы основы: его доля в шансе выйти в группу ЛЧ (те же числа, что и потолок цены при покупке)."""
    import transfers as T
    return T.CL_PRIZE_USD * T.CL_CHANCE_PER_GOAL * T.GOALS_PER_POINT


def room(ptr, ca):
    """Сколько очков до порога, за которым игрок сравнивает себя с клубом; меньше нуля — уже перерос."""
    return OUTGROW - 50 * (ca or 0) - sum(int.from_bytes(M.mem(ptr + o, 2), "little", signed=True) for o in (0xE, 0x10, 0x12))


def rows(gd=None):
    """Опрос игры не чаще раза в FRESH дней. → {имя: {"interest", "end", "usd", "ca", "age"}}"""
    gd = str(gd or R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))[:10]
    try:
        d = json.load(open(OUT, encoding="utf-8"))
        if 0 <= (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(d["date"])).days < FRESH:
            return d["players"]
    except (OSError, ValueError, KeyError):
        d = {}
    import contracts as C
    import willing as W
    pl = [p for p in R.squad(reserves=True)[1] if (p.get("age") or 0) >= 18]
    mem = C.read_memory()
    out, before = {}, d.get("players") or {}
    for p, i in zip(pl, W.ask([p["ptr"] for p in pl])):
        c = mem.get(p["name"]) or {}
        old = (before.get(p["name"]) or {}).get("interest")
        if i in CODES[:2] and old is not None and old not in CODES:
            i = old                                   # 08.02.2011: выставили Карчаву — ответ «уже выставлен» стёр его отказ, и он выпал из продажи
        if i is not None and c.get("kind") not in (None, "LOAN_CONTRACT", "Youth Contract"):
            out[p["name"]] = {"interest": i, "ban": bool(c.get("no_renew")), "end": c.get("end"), "usd": round((p.get("value_gbp") or 0) * 1.9), "ca": p["ca"], "age": p["age"],
                              "rep": int.from_bytes(M.mem(p["ptr"] + 0x10, 2), "little"), "world": int.from_bytes(M.mem(p["ptr"] + 0x12, 2), "little")}      # мировая от ≈2 000 — отказ (contracts.LAST_LONG)
    __import__("safe_json").dump({**d, "date": gd, "players": out}, OUT)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps({"date": gd, "room": {p["name"]: room(p["ptr"], p["ca"]) for p in pl if p["name"] in out},
                            "ban": [n for n, x in out.items() if x["ban"]]}, ensure_ascii=False) + "\n")
    return out


def refusers(gd=None):
    """Кто сейчас откажется продлевать. → {имя}"""
    import willing as W
    info = rows(gd)
    return {n for n, x in info.items() if x.get("ban") or x["interest"] < W.MIN_INTEREST and x["interest"] not in CODES} | too_dear(info, gd) | (gone_already() & set(info))


def gone_already():
    """Уже согласились перейти в другой клуб, когда кончится контракт (scout.offers_to, 25.08.2013: Ахмети и Аветисян). → {имя}"""
    import scout as SC
    try:
        us = R.ES.find_club("FC Baranovichi")
        return {p["name"] for p in R.squad(mode="fast", reserves=True)[1] if any(o["state"] == SC.OFFER_AGREED and o["club"] != us for o in SC.offers_to(p["ptr"]))}
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Договорившиеся с другими клубами не прочитаны", "detail": repr(e)[:150]})
        return set()


DEAR_DAYS = 90


def too_dear(info, gd=None):
    """Согласен продлить, но просит дороже, чем стоит для нас (contracts: «дорого…», в том числе по прогнозу до окна) → тоже уйдёт даром: продавать и искать замену. → {имя}"""
    import contracts as C
    today = datetime.date.fromisoformat(str(gd or R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))[:10])
    out = set()
    for n, v in C._sent().items():
        if n in info and str(((v or {}).get("result") or {}).get("error")).startswith("дорого") and 0 <= (today - datetime.date.fromisoformat(v["date"])).days <= DEAR_DAYS \
                and info[n]["end"] and (datetime.date.fromisoformat(info[n]["end"][:10]) - today).days <= LAST_YEAR:
            out.add(n)
    return out


def last_chance(gd):
    """Не продлят, и до конца контракта меньше LAST_YEAR: не продадим — уйдут даром. → {имя}"""
    today, info = datetime.date.fromisoformat(str(gd)[:10]), rows(gd)
    return {n for n in refusers(gd) if info[n]["end"] and (datetime.date.fromisoformat(info[n]["end"][:10]) - today).days <= LAST_YEAR}


def _busy(pl, gd):
    """Заявлен на еврокубок, и матч этапа впереди: до него не продаём. → {имя}"""
    import fixtures as FX
    import squad_register as S
    if not any(str(f.get("comp") or "").startswith("EUR_") and str(f.get("date") or "")[:10] >= gd for f in FX.fixtures()) \
            and not S.tie_open(datetime.date.fromisoformat(str(gd)[:10])):
        return set()
    return S.entered(pl)


CUP_WORTH = 1 / 3             # Кубок УЕФА против Лиги чемпионов (та же доля, что advance.UEFA_WORTH)


def _cup_spare(pl, gd, busy, info, can=None):
    """Заявленные на еврокубок, кого всё же выгодно отпустить. 08.07.2011: заявка держала всех до последнего матча, а Сандерс ($158 тыс.) и Эскобар в
    ноябре уйдут даром, и после отбора до конца окна — считаные дни. Только те, кто уходит даром: потеря силы ЗАЯВКИ (заменить некем) с
    травмированными как есть × цена пункта × важность турнира × запас MARGIN/2 меньше, чем за него дают. → {имя}"""
    import fixtures as FX
    # 28.07.2011: было «только уходящие даром», но и Карчава (четвёртый нападающий, $594 тыс.) приносит больше, чем заявка теряет
    who = {n for n in refusers(gd) & busy if info[n]["usd"] >= MIN_USD} | last_chance(gd) & busy
    if can is not None:                               # только кого и правда можно продать. 31.07.2011: «отпускали» и Фири (контракт до 2014),
        who &= set(can)                               # отчего его запасной Сандерс казался незаменимым, и его то выставляли, то снимали
    if not who:
        return set()
    cl = any("CHAMPIONS" in str(f.get("comp") or "") and str(f.get("date") or "")[:10] >= gd for f in FX.fixtures())
    # 29.07.2011: Сандерса держали из-за травмы Фири, а тот здоров с 1 августа — к матчу 11-го
    near = min((str(f["date"])[:10] for f in FX.fixtures() if str(f.get("comp") or "").startswith("EUR_") and str(f.get("date") or "")[:10] >= gd), default=gd)
    fit = [p for p in pl if p["name"] in busy and (not p.get("injured") or p.get("out_until") and str(p["out_until"])[:10] < near)]
    price = _point_usd() * (1 if cl else CUP_WORTH) * MARGIN / 2
    out = set()
    for n in sorted(who, key=lambda n: -info[n]["usd"]):                 # по одному: ушёл первый — второй нужнее
        lost = _loss(fit, out, 0, {n}).get(n, 0)
        if max(lost, 0) * price < info[n]["usd"]:
            out.add(n)
    return out


def last_year(gd):
    """Уровень игроков год назад — из снимков (data/attr_snapshots, ближайший к дате). → {имя: уровень}"""
    want, best = datetime.date.fromisoformat(gd) - datetime.timedelta(days=365), None
    for f in (HERE.parent / "data" / "attr_snapshots").glob("*.json"):
        try:
            off = abs((datetime.date.fromisoformat(f.stem) - want).days)
        except ValueError:
            continue
        if off <= 45 and (best is None or off < best[0]):
            best = (off, f)
    return {n: p["ca"] for n, p in json.load(open(best[1], encoding="utf-8"))["players"].items() if p.get("ca")} if best else {}


def wait_gain(p, left, was=None):
    """Во сколько раз дороже продадим через год, чем сейчас (0 — через год полной цены уже не будет). Растущего выгоднее придержать.
    was — уровень год назад: Карчава при средней кривой «вырос» бы на 6, а на деле за год прибавил 2–4 (135 → 137) — остановился."""
    import prospects as P
    if left - 365 < HALF_YEAR:
        return 0.0
    up = P.future(p["ca"], max(p["pa"], p["ca"]), p["age"], years=1) - p["ca"]
    if was:
        up = min(up, max(0, p["ca"] - was))
    return RISK * PER_10 ** (up / 10)


def worth_wait(p, usd, wage, end, gd, was=None):
    """Лишнего, который ещё растёт, клубам пока не предлагаем: за год подорожает больше, чем на две его годовые зарплаты (Кумаре, 19, 112/159: $144 тыс.
    → ≈$256 тыс. при зарплате $1 150). Пришлют хорошую ставку сами — продадим."""
    if not end:
        return False
    left = (datetime.date.fromisoformat(end[:10]) - datetime.date.fromisoformat(str(gd)[:10])).days
    return (wait_gain(p, left, was) - 1) * usd > 2 * 12 * (wage or 0)


def cl_ahead(gd):
    """Мы чемпионы, и отбор Лиги чемпионов ещё впереди: с конца сезона до transfers.CL_LAST."""
    import export_state as E
    import transfers as T
    m, d = int(gd[5:7]), int(gd[8:10])
    return (m >= 11 or (m, d) <= T.CL_LAST) and M.mem(M.u32(M.u32(E.find_club("FC Baranovichi") + 0x68)) + 0x60, 1)[0] == 1


def _paid(pl, pool, info, gd):
    """Сколько за них дадут: оценка игры или, если есть клубы, что ответят на предложение, — цена по их пределу (engine/fax.py).
    22.06.2013: Бернардес — оценка $356 тыс., а «Динамо» Киев даст до $5,6 млн; в 11.2014 он ушёл бы даром. → {имя: $}"""
    usd = {n: info[n]["usd"] for n in pool}
    try:
        import fax as F
        for n, o in F.answers([p for p in pl if p["name"] in pool], {n: info[n]["end"] for n in pool}, gd).items():
            usd[n] = max(usd[n], F.price(o) or 0)
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Сколько дадут клубы — не посчитано", "detail": repr(e)[:150]})
    return usd


_LAST = {}


def to_sell(pl, gd):
    """Отказчики, которых выгоднее продать сейчас. Берём по одному, самых дорогих за единицу потери, и каждый раз считаем состав без уже
    отобранных: пятеро защитников по отдельности «не нужны», а все сразу — дыра. → [(имя, потеря, $)]"""
    import squad_plan as SP
    import swap_wages as SW
    # Когда продавать (data/probe/value_end.py, 18 494 контракта, 02.02.2011): оценка игры держится до последнего полугодия и падает до 0,55;
    # уровень +10 — вдвое дороже, репутация клуба +1000 — тоже. Контракт до 30 ноября → последнее окно полной цены — до 6 апреля того же года
    gd = str(gd)[:10]
    info, no = rows(gd), refusers(gd)
    # 11.03.2011: за одну работу считали 3–4 раза по 5–10 с → пока день, состав и опрос те же, ответ тот же
    key = (gd, tuple(sorted((p["name"], p["ca"], str(p.get("position_raw")), bool(p.get("injured"))) for p in pl)), tuple(sorted(no)))
    if _LAST.get("key") == key:
        return list(_LAST["out"])
    adult = [p for p in pl if (p.get("age") or 0) >= R.MIN_AGE]
    ids = SW.regulars()
    gk = sorted((p for p in adult if R.familiarity(p["position_raw"], "GK") >= 0.7), key=lambda p: -p["scores_ca"]["GK"])[:2]
    today = datetime.date.fromisoformat(gd)
    left = {n: (datetime.date.fromisoformat(x["end"][:10]) - today).days for n, x in info.items() if x["end"]}
    busy = _busy(pl, gd)
    # 05.04.2011: контракты Ренатуса, Токалы, Хорнби и Кёртиса — до ноября 2012-го: зимой 2011/12 по деньгам их выгодно продать, а летом 2012-го отбор
    # ЛЧ — цель всей карьеры. Чемпион до конца отбора играющих не продаёт; потом — в оставшееся окно августа
    group = __import__("transfers").cl_group(gd)
    cl = cl_ahead(gd) or group
    qual = f"{today.year}-10-31" if group else "%d-%02d-%02d" % (today.year + (today.month >= 11), *__import__("transfers").CL_LAST)      # последний день отбора ЛЧ; в группе — пять матчей из шести до 30.11
    # 09.01.2012: держали всех, кто часто начинал матчи: Карчава (потеря 0,02 пункта, $656 тыс.) и Чернорукова (0,2, $368 тыс.) дождались бы августа, когда
    # цена вдвое ниже, а осенью ушли бы даром, как Эскобар и Сандерс 30.11.2011. Теперь у чемпиона цена потери такого — ×GOAL, а не запрет
    regs = {p["name"] for p in adult if M.u32(p["ptr"] + 0xEC) in ids}
    keepers = sum(R.familiarity(p["position_raw"], "GK") >= 0.7 for p in adult)
    hold = SP.quota_keep(pl) | {p["name"] for p in gk if p["name"] in busy or keepers < 3}
    hold |= {n for n in regs if left.get(n, 9999) > LAST_YEAR}
    # 11.07.2012: Премрла и Кошту подписали 04–05.07 на 1,4 года (дольше в наш клуб не идут) и через неделю предложили клубам: новый контракт только что
    # подписавший обсуждать не хочет, а это читалось как «перерос клуб». Новичков (contracts.newcomers) не продаём и здесь, как в payroll_plan
    hold |= __import__("contracts").newcomers(gd)
    was = last_year(gd)
    pool = {p["name"] for p in adult if p["name"] in no and p["name"] not in hold and info[p["name"]]["usd"] >= MIN_USD
            and left.get(p["name"], 9999) <= TERM_DAYS and wait_gain(p, left[p["name"]], was.get(p["name"])) <= 1}
    pool -= busy - _cup_spare(pl, gd, busy, info, pool)
    paid = _paid(adult, pool, info, gd)
    out, gone, point = [], set(), _point_usd()
    try:                                              # 11.03.2011: Ортиса выставили 24.02, сняли 07.03 и выставляли снова — у границы. Уже выставленному порог ниже
        listed = json.load(open(HERE.parent / "data" / "transfer_list.json", encoding="utf-8"))
    except (OSError, ValueError):
        listed = {}
    while pool:
        now, then = _loss(adult, gone, 0, pool), _loss(adult, gone, 1, pool)
        # 08.07.2012: Ренатуса и Кёртиса выставили за недели до отбора: потерю брали за остаток контракта (145 дней → ×0,4), а в отборе она полная —
        # пункт силы и оценён в шансе его пройти. Контракт кончается после отбора → до CL_LAST цена без скидки; в августе, до конца окна, — как раньше
        part = {n: 1 if cl and (today + datetime.timedelta(days=left[n])).isoformat() > qual else max(left[n], 0) / 365 for n in pool}
        cost = {n: max(now[n], then[n]) if left[n] > LAST_YEAR else now[n] * part[n] for n in pool}
        ok = [n for n in pool if max(cost[n], 0) * point * (MARGIN / 2 if n in listed else MARGIN) * (GOAL if cl and n in regs else 1) < paid[n]]
        if not ok:
            break
        n = max(ok, key=lambda n: (n in listed, paid[n] / (max(cost[n], 0) + 0.02)))      # выставленные — первыми
        out.append((n, round(cost[n], 2), paid[n]))
        gone.add(n)
        pool.discard(n)
    _LAST.update(key=key, out=tuple(out))
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    day, squad = R.squad(reserves=True)
    for n_, x_ in sorted(rows(day).items(), key=lambda kv: kv[1]["interest"]):
        print(f"{n_:26}{x_['interest']:>8} {x_['end']} ${x_['usd']:,}")
    print("на продажу:", to_sell(squad, day))
