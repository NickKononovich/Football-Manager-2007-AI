"""Обмен зарплат зимой и летом: расстаться с теми, чья зарплата не окупается, если на это место приходит игрок, который даёт больше.
28.10.2006: свободно $1 105; второй вратарь (28/40) получает $380, в дубле такой же за $40; эти деньги — ещё один игрок основы (+2,5).
Порядок по слову пользователя. Рынок — последний просмотр market.find (data/market.json).
  python swap_wages.py — кого и ради кого (без увольнения)"""
import datetime
import itertools
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

MIN_WAGE, LOSS, GAIN, FRESH = 60, 0.15, 0.5, 12      # 18.12.2026 («агрессивнее освобождать место»): GAIN было 1.0      # с какой зарплаты смотрим; насколько основа может ослабеть; чистая прибавка; дней рынку; уходов за раз
ABSENT = 0.12
KEEPER, LAST_DAYS = 0, 2                                    # уровень настоящего вратаря; дней до конца окна, когда менять уже поздно (Гаши 21→24.02.2008: от согласия клуба до подписи 3 дня; клуб отвечает за 2–3; отпускаем только после согласия)
PER_POINT = 4000                                             # $ разовой выплаты, которые стоит пункт силы основы (как transfers.PER_GAIN)


NEW_DAYS = 120


FREE_FRESH = 21           # список согласных свободных обновляется раз в неделю, в окно; старше трёх недель не верим


def newcomers(today):
    """Кто подписан у нас недавно — по спискам отправленных предложений."""
    import transfers as T
    out = set()
    for path in (T.SENT, HERE.parent / "data" / "willing_sent.json", HERE.parent / "data" / "offers_out.json"):
        try:
            for v in json.load(open(path, encoding="utf-8")).values():
                if v.get("sent", True) and not v.get("over") and 0 <= (today - datetime.date.fromisoformat(v["date"])).days < NEW_DAYS:
                    out.add(v["name"])
        except (OSError, ValueError, KeyError):
            continue
    return out


def regulars(last=6, need=3):
    """Номера игроков, начинавших в основе хотя бы need из last последних матчей (data/match_live).
    13.08.2009 (пользователь):
    паспортная сила звала Демидчика лишним (10,9), а он капитан и главный бомбардир (9 и 2 гола 08.08) — по игре он основа."""
    import collections
    files = sorted(f for f in (HERE.parent / "data" / "match_live").glob("20??-??-??.json"))[::-1]
    c, seen = collections.Counter(), 0
    for f in files[:40]:                              # 08.02.2011: товарищеские не в счёт — в них играют все (Карчава стал «основным» и ушёл с продажи)
        if seen >= last:
            break
        try:
            m = json.load(open(f, encoding="utf-8"))
            if "FRIENDL" in str(m.get("comp") or "").upper():
                continue
            seen += 1
            for r in m["frames"][-1]["rows"][m["us"]][:11]:
                c[int(r[0])] += 1
        except (OSError, ValueError, KeyError, IndexError):
            continue
    return {u for u, n in c.items() if n >= need}


def losers(pl, gd):
    """Кого можно отпустить: основа почти не слабеет, замена на позиции есть, расти ему некуда. → [{p, wage, pay, loss}]"""
    import contracts as C
    import reserves as V
    import squad_plan as S
    import willing as W
    today, mem, out = datetime.date.fromisoformat(gd), C.read_memory(), []
    fresh = newcomers(today)
    try:
        playing = regulars()
    except Exception:
        playing = set()
    fit = lambda q: not q.get("injured") or bool(q.get("out_until")) and (datetime.date.fromisoformat(q["out_until"]) - today).days <= 7
    for p in pl:
        c = mem.get(p["name"]) or {}
        w, age = c.get("wage") or 0, p.get("age") or 30
        if w < MIN_WAGE or not c.get("end") or c.get("kind") == "LOAN_CONTRACT" or age <= 21 and p["pa"] - p["ca"] >= 25:
            continue
        if p.get("ptr") and M.u32(p["ptr"] + 0xEC) in playing:      # играет в основе — обменом не отпускаем
            continue
        if p["name"] in fresh:                        # 13.08.2007: Родригеса (88) взяли 25.07 и через три недели уволили — новичкам даём NEW_DAYS дней
            continue
        rest = [q for q in pl if q is not p]
        # 23.05.2007: Свиркова (91) отпустили, Ботвиньев сломался, в ворота вышел юниор 31, 1:4 → двух вратарей от KEEPER держим всегда
        # 18.12.2026 (пользователь): без порога
        # уровня — после ухода должно остаться два доступных вратаря (здоров, взрослый, не в аренде)
        keeper = lambda q: R.familiarity(q["position_raw"], "GK") >= 0.7
        ready = lambda q: not q.get("injured") and (q.get("age") or 0) >= R.MIN_AGE
        # и ещё (пользователь): два сильнейших вратаря
        # не уходят вовсе — иначе вторым становится заметно слабее (Ботвиньев 121 → Н'Дьяй 117)
        gk2 = sorted((q for q in pl if keeper(q) and ready(q)), key=lambda q: -(q.get("scores_ca") or q["scores"])["GK"])[:2]
        if keeper(p) and (p in gk2 or sum(keeper(q) and ready(q) for q in rest) < 2):
            continue
        roles = [r for r in V.HEALTHY if R.familiarity(p["position_raw"], r) >= S.NATIVE]
        alike = {r: sum(R.familiarity(q["position_raw"], r) >= S.NATIVE and q["ca"] >= p["ca"] - 10 and (q.get("age") or 0) >= R.MIN_AGE and fit(q) for q in rest) for r in roles}
        # 21.07.2007 (пользователь): было, а справа норма — один, то есть разрешали ноль; к тому же считали травмированных
        if not roles or any(n < V.HEALTHY[r] for r, n in alike.items()):
            continue
        loss = W.team_gain(rest, p)
        if loss <= LOSS:
            # 18.03.2007: запасной нужен, когда основного нет (травмирован примерно каждый восьмой день); второй вратарь 91 против 28 в дубле — не «0»
            first = max((q for q in rest if any(R.familiarity(q["position_raw"], r) >= S.NATIVE for r in roles)), key=lambda q: q["ca"], default=None)
            loss = round(loss + ABSENT * W.team_gain([q for q in rest if q is not first], p), 2)
            out.append({"p": p, "name": p["name"], "wage": w, "loss": loss, "pay": round(w * max(0, (datetime.date.fromisoformat(c["end"]) - today).days) / 30.4)})
    return out


def asked(uid):
    """Сколько игрок уже просил у нас (data/wage_asks.json): расчёт даёт частичный контракт, а Виса на полный попросил $1 600 вместо $920."""
    import transfers as T
    try:
        return int((json.load(open(T.ASKS, encoding="utf-8")).get(str(uid)) or {}).get("want") or 0)
    except (OSError, ValueError, AttributeError):
        return 0


def locals_(today):
    """Белорусы для обмена: их ищет transfers.find, в market.json они не попадают. 05.03.2008: клуб Демидчика (центр, 121) согласился на $6 000, а под потолком
    было $4 — и обмен его не видел. → список в том же виде, что у рынка"""
    import scout as SC
    import transfers as T
    import wage_ask as A
    d = json.load(open(T.OUT, encoding="utf-8")) if T.OUT.exists() else {"date": "1900-01-01"}
    if not 0 <= (today - datetime.date.fromisoformat(d["date"])).days <= FRESH:
        d = T.find()
    out = []
    for x in d["list"]:
        pv = SC.by_uid(x["uid"])
        want = max(A.ask(pv) or 0, asked(x["uid"])) if pv else None
        if want and (x.get("team_gain") or 0) > 0:
            out.append({**x, "wage": want, "usd": T.bid(x.get("value") or 0), "value": round(T.worth(x, x["team_gain"]), 2), "free": False, "home": True})
    return out


def frees_(today, skip):
    """Свободные, уже согласные к нам (willing.json). 05.07.2006: белорус Бахно (FC 86, запрос ≈$106, основа +1,5) в обмен не попадал —
    рынок держит только слабейшие позиции, а белорусов transfers.find ищет лишь в клубах. skip — кто уже есть в списке рынка."""
    import transfers as T
    import willing as V
    import wage_ask as A
    import scout as SC
    d = json.load(open(V.OUT, encoding="utf-8")) if V.OUT.exists() else {"date": "1900-01-01", "list": []}
    if not 0 <= (today - datetime.date.fromisoformat(d["date"])).days <= FREE_FRESH:
        return []
    sent = json.load(open(V.SENT, encoding="utf-8")) if V.SENT.exists() else {}
    late = lambda u: u in sent and 0 <= (today - datetime.date.fromisoformat(sent[u]["date"])).days < V.RETRY
    out = []
    for x in sorted((x for x in d["list"] if x.get("fills") and (x.get("team_gain") or 0) >= V.MIN_TEAM_GAIN), key=lambda x: -x["team_gain"])[:40]:
        if x["uid"] in skip or late(str(x["uid"])):
            continue
        pv = SC.by_uid(x["uid"])
        if not pv or M.u32(pv + 0x38):                # ушёл из свободных (нашёл клуб) — список недельной давности
            continue
        ask, told = A.ask(pv) or 0, asked(x["uid"])
        want = max(ask, told)
        if want:
            out.append({**x, "role": x["fills"], "wage": want, "usd": 0, "value": round(T.worth(x, x["team_gain"]), 2), "free": True})
    return out


def bare(pl, gone):
    """Останется ли позиция ниже нормы здоровых, если уйдут все gone сразу (поодиночке losers это уже проверил)."""
    import reserves as V
    rest = [p for p in pl if p["name"] not in gone and not p.get("injured") and (p.get("age") or 0) >= R.MIN_AGE and p["ca"] >= GROWN]
    have = lambda people, r: sum(R.familiarity(p["position_raw"], r) >= 0.9 for p in people)
    now = [p for p in pl if not p.get("injured") and (p.get("age") or 0) >= R.MIN_AGE and p["ca"] >= GROWN]
    return any(have(rest, r) < min(V.HEALTHY[r], have(now, r)) for r in V.HEALTHY)


def talents_(today):
    """Таланты для обмена: ценность — польза сейчас и через три года (prospects.long_value)."""
    import prospects as P
    import scout as SC
    import wage_ask as A
    d = json.load(open(P.OUT, encoding="utf-8")) if P.OUT.exists() else {"date": "1900-01-01", "list": []}
    if not 0 <= (today - datetime.date.fromisoformat(d["date"])).days <= FRESH:
        d = P.find()
    gd, sq = R.squad(reserves=True)
    out = []
    for x in d["list"][:10]:
        pv = SC.by_uid(x["uid"])
        want = max(A.ask(pv) or 0, asked(x["uid"])) if pv else None
        v = P.long_value(x["uid"], sq, gd) if want else None
        if v and x["role"] != "GK":
            out.append({**x, "wage": want, "team_gain": v["now"], "value": round(v["value"] - __import__("transfers").real(x["usd"]) / 25000, 2), "prospect": True})
    return out


PAY_NOW, EACH = 0.3, 0.05     # выплата уволенному — та же зарплата, что мы и так отдали бы до конца контракта, только сразу: считаем её за треть; и чуть жаль каждого уходящего


def groups(pl, gd):
    """Все сочетания уходящих, которые можно себе позволить: [(список, цена в пунктах силы)]. Числа людей не ограничиваем (03.04.2008, пользователь) — держат деньги, норма здоровых на позиции и шестнадцать сильнейших, которых даром не отдаём (Пикадо, 108)."""
    import money_plan
    import transfers as T
    import wage_guess as G
    core = {p["name"] for p in sorted(pl, key=lambda p: -p["ca"])[:CORE]}
    cand = sorted((x for x in losers(pl, gd) if x["name"] not in core), key=lambda x: -x["wage"])[:9]
    limit, point, res, ok = T.SHARE * T.budget_usd()[1], G.point_usd(), [], {}
    for n in range(1, len(cand) + 1):
        for s in itertools.combinations(cand, n):
            pay = sum(x["pay"] for x in s)
            if pay > limit or n > 1 and bare(pl, {x["name"] for x in s}):
                continue
            step = round(pay, -4)
            if step not in ok:
                ok[step] = money_plan.can_spend(cost_usd=pay)
            if ok[step]:
                res.append((list(s), sum(x["loss"] for x in s) + PAY_NOW * pay / point + EACH * n))
    return res


def plan():
    """→ (кого отпустить, кто придёт, чистая прибавка, кто пришёл бы и так) или None."""
    import transfer_list as TL
    import transfers as T
    import wage_guess as G
    import money_plan
    gd, pl = R.squad(reserves=True)
    today = datetime.date.fromisoformat(gd)
    path = HERE.parent / "data" / "market.json"
    m = json.load(open(path, encoding="utf-8")) if path.exists() else {"date": "1900-01-01"}
    if not 0 <= (today - datetime.date.fromisoformat(m["date"])).days <= FRESH:      # рынок давно не смотрели (14 с)
        import market
        m = market.find()
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    room = T.open_room(sent) * 0.97
    frees = frees_(today, {x["uid"] for x in m["list"]})
    items = G.with_fee([x for x in m["list"] + locals_(today) + talents_(today) + frees if str(x["uid"]) not in sent], today, G.point_usd())
    now = G.best_set(items, room, most=1)
    worth = lambda s: sum(x["value"] for x in s)
    best = None
    for out, cost in groups(pl, gd):
        new = G.best_set(items, room + 0.97 * sum(x["wage"] for x in out), most=1)      # один новичок: сначала договориться с ним, потом отпускать
        net = worth(new) - worth(now) - cost
        if net >= GAIN and (best is None or net > best[2] + 0.05):
            best = (out, new, round(net, 1), now)
    return best


FULL = 0.1                # свободно меньше этой доли потолка — усиливаться можно только обменом
DEAR, STARTER_GAIN = 0.04, 1.0                       # «дорогой» — от этой доли потолка зарплат; насколько сильнее должна стать основа (сумма по 11 местам, уровень/10)


def entry(pl, gd, name):
    """Запись об уходящем, как в losers, но для любого игрока: {p, name, wage, pay, loss}."""
    import contracts as C
    import willing as W
    p = next((q for q in pl if q["name"] == name), None)
    c = C.read_memory().get(name) or {}
    if not p or not c.get("wage") or not c.get("end") or c.get("kind") == "LOAN_CONTRACT":
        return None
    days = (datetime.date.fromisoformat(c["end"]) - datetime.date.fromisoformat(gd)).days
    return {"p": p, "name": name, "wage": c["wage"], "pay": round(c["wage"] * max(0, days) / 30.4), "loss": W.team_gain([q for q in pl if q is not p], p)}


def starters(top=6, pool=22):
    """Дорогого игрока основы — на более сильного за те же деньги. 22.09.2007: Дарчидзе (90) получает $1 840 при потолке $14 577, а рынок за столько даёт 110+.
    Считаем силу одиннадцати целиком: без него и с новичком. → (кто уходит, кто приходит, прибавка за вычетом выплаты) или None"""
    import contracts as C
    import loans as L
    import market as K
    import reserves as V
    import transfers as T
    import transfer_list as TL
    import wage_guess as G
    gd, pl = R.squad(reserves=True)
    today = datetime.date.fromisoformat(gd)
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    room, cap, fresh = T.open_room(sent) * 0.97, TL.budget()[1], newcomers(today)
    path = HERE.parent / "data" / "market.json"
    m = json.load(open(path, encoding="utf-8")) if path.exists() else {"date": "1900-01-01"}
    if not 0 <= (today - datetime.date.fromisoformat(m["date"])).days <= FRESH:
        m = K.find()
    point, mem = G.point_usd(), C.read_memory()

    def power(people):
        xi, _ = R.pick_442([{**q, "condition": 100.0, "sharp": 100.0, "injured": False} for q in people])
        return sum(q["scores_ca"][R.SLOTS_442[i]] for i, q in enumerate(xi))
    core = regulars()                                 # решение пользователя 12.09.2009: кто играет в основе (3 из последних 6), обмену не подлежит
    dear = sorted((p for p in pl if (mem.get(p["name"]) or {}).get("wage", 0) >= DEAR * cap and p["name"] not in fresh and M.u32(p["ptr"] + 0xEC) not in core
                   and not ((p.get("age") or 30) <= 21 and p["pa"] - p["ca"] >= 25)), key=lambda p: -mem[p["name"]]["wage"])[:top]
    items = {x["uid"]: x for x in G.with_fee([x for x in m["list"] + locals_(today) if str(x["uid"]) not in sent], today, point)}
    people = {q["uid"]: q for q in L.players(set(sorted(items, key=lambda u: -items[u]["ca"])[:pool] + sorted(items, key=lambda u: -items[u]["value"])[:pool]), gd)}
    base, best, single = power(pl), None, []
    for p in dear:
        o = entry(pl, gd, p["name"])
        if not o or o["pay"] > T.SHARE * T.budget_usd()[1]:
            continue
        rest = [q for q in pl if q is not p]
        for u, q in people.items():
            x = items[u]
            if x["wage"] > room + 0.97 * o["wage"]:
                continue
            after = rest + [q]
            thin = [r for r in V.HEALTHY if R.familiarity(p["position_raw"], r) >= 0.9
                    and sum(R.familiarity(z["position_raw"], r) >= 0.9 and not z.get("injured") and (z.get("age") or 0) >= R.MIN_AGE for z in after) < V.HEALTHY[r]]
            if thin:
                continue
            net = power(after) - base - (o["pay"] + T.real(x.get("usd", 0)) + x.get("fee_usd", 0)) / point
            single.append((net, o, x, after))
            if net >= STARTER_GAIN and (best is None or net > best[2]):
                best = (o, x, round(net, 1))
    # за одного дорогого часто приходят двое: Дарчидзе $1 840 = Пелайо (MC 116, $617) и Фрейзер (FC 114, $697). Второго позовёт рынок, когда место освободится
    by_out = {}
    for t in sorted(single, key=lambda t: -t[0]):
        by_out.setdefault(t[1]["name"], []).append(t)
    for ts in by_out.values():
        for net, o, x, after in ts[:3]:
            left = room + 0.97 * o["wage"] - x["wage"]
            for u, q in sorted(people.items(), key=lambda t: -items[t[0]]["value"])[:14]:
                y = items[u]
                if u == x["uid"] or y["wage"] > left or y["role"] == x["role"]:
                    continue
                two = power(after + [q]) - base - (o["pay"] + sum(T.real(z.get("usd", 0)) + z.get("fee_usd", 0) for z in (x, y))) / point
                if two >= STARTER_GAIN and (best is None or two > best[2] + 0.3):
                    best = (o, x, round(two, 1), y)
    return best


HOPELESS, KEEP_ALL, KEEP_GK = 60, 25, 3              # потолок юниора, с которым он никогда не дорастёт даже до скамейки Первой лиги; людей в клубе; вратарей
# 21.12.2026: людей было 32 — моё число без причины; 25 = первая команда (squad_plan.MAX_FIRST 22) и трое про запас: 11 безнадёжных юниоров
# по $40 занимали $440 из $3 982 — это игрок основы Первой лиги


YOUTH_WAGE = 100                                     # 18.12.2026: дешёвый контракт — до $100 в месяц


def youths(send=True):
    """Юниоры без будущего уходят, когда под потолком зарплат тесно. 23.03.2007: 27 юниоров получали по $40 — $1 080 в месяц, это целый
    игрок основы, а отпустить их можно даром (выплаты за молодёжный контракт нет)."""
    import contracts as C
    import fmapi
    import transfer_list as TL
    import transfers as T
    gd, pl = R.squad(reserves=True)
    # 18.12.2026 (пользователь — Кононов, 18 лет, 26/26, $40, контракт без срока):
    # раньше — только и только когда тесно в зарплатах. Теперь всегда («держать в тонусе») и любой дешёвый контракт
    mem, keepers = C.read_memory(), sum(R.familiarity(p["position_raw"], "GK") >= 0.7 for p in pl)
    cheap = lambda p: (mem.get(p["name"]) or {}).get("kind") == "Youth Contract" or ((mem.get(p["name"]) or {}).get("wage") or 0) <= YOUTH_WAGE
    # юношеский контракт расторгается даром в любом возрасте — ждать 17 лет незачем (потолок у игрока не меняется); взрослый — с 17
    old_enough = lambda p: (mem.get(p["name"]) or {}).get("kind") == "Youth Contract" or (p.get("age") or 0) >= 17
    todo = [p for p in pl if cheap(p) and (p.get("age") or 0) >= 17 and p["pa"] < HOPELESS and p["ca"] < GROWN]
    # 23.12.2026 (пользователь): по прогнозу карточки (prospects_watch.outlook —
    # ) — тоже без будущего, если не нужен: не в плане состава, не держит квоту воспитанников (клуба 4 / страны 8
    # для еврозаявки — держим лучших по силе с запасом QUOTA_SPARE) и не вратарь сверх KEEP_GK
    try:
        import squad_register as SQ
        view = {x["name"]: x for x in json.load(open(HERE.parent / "data" / "squad_view.json", encoding="utf-8"))["players"]}
        plan_keep = json.load(open(HERE.parent / "data" / "squad_plan.json", encoding="utf-8")).get("keep", {})
        quota = SQ.quota_need(pl)
        try:                                         # заявка на еврокубки нам пока не грозит (Первая лига) — под её квоту безнадёжных не держим
            import next_league
            if not next_league.active():
                quota = set()
        except Exception:
            pass
        never = [p for p in pl if cheap(p) and old_enough(p) and p["name"] not in plan_keep and p["name"] not in quota
                 and str((view.get(p["name"]) or {}).get("eta_why") or "").startswith("потолка")]
        todo = [p for p in todo if p["name"] not in quota]           # 14.07.2009: первый список квоту не смотрел — отпустили заявленного Рябцева
        todo += [p for p in never if p not in todo]
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Без будущего: прогноз карточки не прочитан", "detail": repr(e)[:150]})
    out, left, saved = [], len(pl), 0
    for p in sorted(todo, key=lambda p: (p["pa"], p["ca"])):
        gk = R.familiarity(p["position_raw"], "GK") >= 0.7
        if left <= KEEP_ALL or gk and keepers <= KEEP_GK:
            continue
        c = mem.get(p["name"]) or {}
        # 23.12.2026 (новая карьера: шесть «остановились — игра просит $2–3 тыс., ждали $660–900»): игра просит зарплату до конца контракта
        # (Хорошко $70 × 32 мес. ≈ $2 тыс., Симакович $55 × 44 ≈ $3 тыс.). Больше года осталось — диалог не открываем (не «сорванное»):
        # ему путь через трансфер, расторжение по согласию и «залежавшихся» (pay_off)
        if c.get("end") and c.get("wage") and (datetime.date.fromisoformat(c["end"]) - datetime.date.fromisoformat(gd)).days / 30.4 > 12:
            continue
        if send and TL.release(p, 12 * (c.get("wage") or 0), f"без будущего: {p.get('age')} лет, потолок {p['pa']}") is None:
            continue
        out.append(p["name"])
        left, keepers, saved = left - 1, keepers - gk, saved + (mem[p["name"]].get("wage") or 0)
    if out and send:
        import fmui as U
        U.open_menu_link("Manager", "Baranovichi Tactics")
        fmapi.log({"type": "decision", "text": f"Отпущены юниоры без будущего: {len(out)}, свободно +${saved:,} в месяц", "detail": ", ".join(out)})
    return out if send else (out, saved)


def run(send=True):
    import fmapi
    import search_window
    import transfer_list as TL
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    if not search_window.is_open(datetime.date.fromisoformat(gd)):
        return []
    # 13.02.2007: потолок вырос с $8 147 до $17 500, свободно $7 300, а скрипт предлагал клубам Брещенко (основа, 81/112) ради González — места
    # хватает обоим. Проверка места была только для богатого клуба → теперь для всех: обмен нужен, лишь когда места нет
    if send and TL.poor():
        youths()
    # 25.03.2008: потолок вырос до $33 083, а обмен всё равно нужен, когда потолок выбран → смотрим на место, а не на «бедность»
    import transfers as T
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    if T.free_room(sent) >= FULL * TL.budget()[1]:
        return []
    if send and not TL.poor():
        youths()
    today = datetime.date.fromisoformat(gd)
    if search_window.market_open(today) and not search_window.market_open(today + datetime.timedelta(days=LAST_DAYS)):
        return []                                     # 30.03.2007: отпустили двоих ради Демиана, а окно закрылось 06.04 — он не приехал
    b = plan()
    s = starters()
    if s and (not b or s[2] > b[2]):                  # выгоднее поменять дорогого игрока основы
        b = ([s[0]], [s[1]], s[2], [])
        if len(s) > 3:
            fmapi.log({"type": "review", "text": f"Обмен: за {s[0]['name']} (${s[0]['wage']:,}) поместятся двое", "detail": f"{s[1]['name']} {s[1]['role']} {s[1]['ca']} и {s[3]['name']} {s[3]['role']} {s[3]['ca']}; основа +{s[2]} за вычетом выплат"})
    if not b:
        return []
    out, new, net, now = b
    x = next((x for x in new if x not in now), None)
    if not x:
        return []
    names = [o["name"] for o in out]
    note = f"если придёт, отпустим {', '.join(names)}; прибавка +{net}"
    if not send:
        print("позовём", x["name"], x["ca"], f"${x['wage']:,}", note)
        return names
    # 14.07.2007 (пользователь): порядок был. Теперь: клуб согласен → видим запрос игрока → освобождаем место
    import transfers as T
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    if T.HOLD.exists() and T.held() or any(v.get("swap") and v.get("sent") and not v.get("over") and T._days(gd, v["date"]) <= 14 for v in sent.values()):
        return []                                     # один обмен уже идёт
    # 22.07.2008: Джуринский (MC 90) — клуб согласился, а в зарплатах $5 при нужных $702; Чудука только предложили клубам → сорванное
    # предложение (цель — 0). Без увольнений обмен держится на уходе лишних, значит, сначала уход, потом приглашение
    room = T.free_room(sent)
    need = round((x.get("wage") or 0) * 1.02)
    if need and room < need:
        # 24.08.2009: увольнение и обмен идут раз в 3 дня — место появилось бы 27-го, а звать стали бы 30-го, когда поздно. Отпускаем сразу и
        # держим место именем новичка: завтра его позовёт again (каждый день)
        gone = TL.pay_off(waiting=need) if search_window.market_open(today + datetime.timedelta(days=LAST_DAYS)) else []
        if gone:
            __import__("safe_json").dump({"uid": x["uid"], "name": x["name"], "role": x.get("role"), "usd": x.get("usd") or 0, "gain": x.get("team_gain") or x.get("gain"),
                                          "free": bool(x.get("free")), "prospect": bool(x.get("prospect")), "value": x.get("value"), "want": need, "date": gd,
                                          "out": [g[0] for g in gone]}, T.HOLD)
            fmapi.log({"type": "decision", "text": f"Обмен: место под {x['name']} — отпущен залежавшийся {', '.join(g[0] for g in gone)}",
                       "detail": f"нужно ${need:,} в месяц, выплата ${sum(g[4] for g in gone):,} — та же зарплата до конца контракта; завтра зовём"})
            return []
        soft_exit(names)
        fmapi.log({"type": "review", "text": f"Обмен: {x['name']} — сначала уходят {', '.join(names)}, потом зовём",
                   "detail": f"ждём ≈${need:,} в зарплатах, свободно ${round(room):,}; уходящие предложены клубам и в аренду"})
        return []
    invite(x, sent, gd, swap=names, note=note)
    return []


def invite(x, sent, gd, swap=None, note=""):
    """Предложение клубу (или контракт, если клуба нет). swap — кого отпустим, когда станет ясен запрос."""
    import fmapi
    import transfers as T
    import market as K
    usd = 0 if x["free"] else (x.get("usd_bid") or T.bid(x["usd"]))
    if usd and not T.allow(usd):
        return False
    top = round(K.WAGE_BASE + K.WAGE_GAIN * (x.get("team_gain") or x.get("gain") or 1))
    r = T.approach(x, usd, True, f"Обмен: зовём {x.get('role') or ''} {x['name']} (уровень {x.get('ca') or '?'}), ${usd:,}; {note}", max_wage=top)
    if r.get("over_budget") and swap and r.get("want"):      # свободный игрок назвал цену сразу
        return freed({**x, "usd": 0}, r["want"], swap)
    gain = x.get("team_gain") or x.get("gain") or 1
    if x.get("prospect"):                             # 02.08.2008: Давиле потолок цены $12 777 (только польза сейчас, +1), а как «на вырост» 03.07 — $78 605; талант ценим как в prospects: польза сейчас и через три года, не меньше 2× оценки игры
        gain = max(gain, x.get("value") or 0, max(2 * (x.get("usd") or 0), 6000) / (T.PER_GAIN * T.wealth()))
    sent[str(x["uid"])] = {"name": x["name"], "date": gd, "usd": usd, "role": x.get("role"), "market": True, "max_wage": top, "gain": round(gain, 2), "team_gain": None if x.get("prospect") else x.get("team_gain"),
                           "sent": bool(r.get("sent")), "error": r.get("error"), **({"swap": swap} if swap else {}), **({"free": True} if x["free"] else {})}
    T.save_sent(sent)
    if not r.get("sent"):
        fmapi.log({"type": "review" if r.get("skipped") else "alert", "text": f"Обмен: {x['name']} — предложение не ушло", "detail": str(r)[:250]})
    elif swap:
        soft_exit(swap)
    return bool(r.get("sent"))


SOFT, SOFT_AGAIN = HERE.parent / "data" / "soft_exit.json", 21      # дней до повторного предложения того же игрока клубам


def soft_exit(names):
    """Пока клуб новичка думает (2–5 дней), предлагаем лишних клубам: на трансфер за любую цену и в аренду с их зарплатой. Уйдёт сам — увольнять не придётся.
    18.08.2007 (пользователь)."""
    import contracts as C
    import fmapi
    import transfer_list as TL
    mem = C.read_memory()
    gd, pl = R.squad(reserves=True)
    # 01.02.2007: одних и тех же пятерых выставляли заново при каждом проходе (13.12, 04.01, 07.01, 22.01, 01.02) — по 90 с экранов впустую
    was = json.load(open(SOFT, encoding="utf-8")) if SOFT.exists() else {}
    for p in pl:
        if p["name"] not in names or p.get("injured") or p["name"] in was and 0 <= (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(was[p["name"]])).days < SOFT_AGAIN:
            continue
        was[p["name"]] = gd
        __import__("safe_json").dump(was, SOFT)
        try:
            r = TL.set_status(p)
            # 13.02.2007: Брещенко выставили, а в списке выставленных его нет → recall («снова нужен») его не вернул бы
            listed = json.load(open(TL.DONE, encoding="utf-8")) if TL.DONE.exists() else {}
            if r.get("ok") and p["name"] not in listed:
                listed[p["name"]] = gd
                __import__("safe_json").dump(listed, TL.DONE)
            TL.loan_out(who=[((mem.get(p["name"]) or {}).get("wage") or 0, p, 0)])
            fmapi.log({"type": "decision", "text": f"{p['name']}: предлагаем клубам, чтобы не увольнять", "detail": f"на трансфер и в аренду; {str(r)[:120]}"})
        except Exception as e:
            fmapi.log({"type": "review", "text": f"{p['name']}: клубам предложить не вышло", "detail": repr(e)[:150]})


def freed(x, want, names):
    """Клуб согласен, игрок назвал зарплату want → отпускаем ровно столько, сколько нужно, и держим место только для него."""
    import fmapi
    import transfer_list as TL
    import transfers as T
    import wage_guess as G
    gd, pl = R.squad(reserves=True)
    today = datetime.date.fromisoformat(gd)
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    room = T.free_room(sent, skip=x["uid"])
    try:                                              # талант нужен надолго: сперва пробуем уместить длинный контракт
        import prospects
        import scout as SC
        value = (prospects.long_value(x["uid"], pl, gd) or {}).get("value")
        young = (R.ES.read_player(SC.by_uid(int(x["uid"])), gd).get("age") or 30) <= 21
    except Exception:
        value, young = None, False
    best = need = None
    for years in ((3.5, 1.5) if young else (1.5,)):
        need = round(G.lowest(want, today, years) * 1.02)
        if room >= need:
            best = ([], 0.0)
            break
        fit = [g for g in groups(pl, gd) if room + sum(o["wage"] for o in g[0]) >= need]      # 03.04.2008: Виса попросил $1 600 вместо $920, а искали только среди заранее названных
        best = min(fit, key=lambda g: g[1], default=None)
        if best and (value is None or value - best[1] >= GAIN / 2):
            break
        best = None
    if best is None:
        fmapi.log({"type": "review", "text": f"Обмен не состоится: {x['name']} просит ${want:,}", "detail": f"нужно ${need:,}, свободно ${round(room):,}; отпускать ради него невыгодно или некого"})
        return False
    out = best[0]
    if out:
        # 12.09.2009, пользователь. Четыре обмена (Виса, Стеванович, Мвамба, Эббот) уволили пятерых за
        # $137 000 и не подписали никого: письмо о переговорах ждать не может, а уволенный уходит из ведомости назавтра.
        # Теперь лишних только предлагаем клубам и в аренду; новичка позовут обычные покупки, когда место правда освободится
        soft_exit([o["name"] for o in out])
        fmapi.log({"type": "decision", "text": f"Обмен: {x['name']} просит ${want:,} — сейчас места нет, никого не увольняем",
                   "detail": f"нужно ${need:,}, свободно ${round(room):,}; клубам и в аренду предложены {', '.join(o['name'] for o in out)}"})
        return False
    json.dump({"uid": x["uid"], "name": x["name"], "role": x.get("role"), "usd": x.get("usd") or 0, "gain": x.get("gain"), "free": bool(x.get("free")), "want": need, "date": gd, "out": [o["name"] for o in out]},
              open(T.HOLD, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    fmapi.log({"type": "decision", "text": f"Место для {x['name']} готово: ${need:,} в месяц", "detail": f"отпущены {', '.join(o['name'] for o in out) or 'никто'}; другим это место не отдаём"})
    return True


def again(sent):
    """Место освободилось — зовём того, ради кого освобождали (каждый день, из transfers.answers)."""
    import fmapi
    import transfers as T
    if not T.HOLD.exists():
        return False
    h = json.load(open(T.HOLD, encoding="utf-8"))
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    v = sent.get(str(h["uid"])) or {}
    if not T.held():                                  # пришёл или срок вышел
        if T.HOLD.exists() and T._days(gd, h["date"]) > 21:
            T.HOLD.unlink()
            fmapi.log({"type": "alert", "text": f"Обмен: {h['name']} так и не пришёл, место отдаём другим", "detail": f"отпущены были {', '.join(h.get('out') or [])}"})
        return False
    if T._days(gd, h["date"]) < 1:                    # 13.08.2007: уволенный уходит из ведомости только завтра — в тот же день места ещё нет, а мы уже сдавались
        return False
    if (v.get("contract") or {}).get("want") and not v.get("over"):
        return False                                  # контракт уже предложен: его зарплата посчитана, ждём ответа
    need, room = T.expect(h["uid"]), T.free_room(sent, skip=h["uid"])
    asked = str(h["uid"]) in (json.load(open(T.ASKS, encoding="utf-8")) if T.ASKS.exists() else {})
    if asked and need > room:                         # 18.07.2007: Гаши ждали за $831, он попросил $2 700 → не потянем, место не держим
        T.HOLD.unlink()
        fmapi.log({"type": "review", "text": f"Обмен: {h['name']} просит больше, чем мы можем, место отдаём другим", "detail": f"даже с разовой выплатой ${need:,} в месяц, а свободно ${round(room):,}"})
        return False
    if v.get("sent") and not v.get("over"):
        return False                                  # уже зовём
    if v.get("over") or h.get("tries", 0) >= 3 or T.free_room(sent, skip=h["uid"]) < h["want"]:
        if v.get("over") or h.get("tries", 0) >= 3:
            T.HOLD.unlink()
            fmapi.log({"type": "alert", "text": f"Обмен: {h['name']} не идёт, место отдаём другим", "detail": str(v.get("over") or v.get("error"))[:200]})
        return False
    h["tries"] = h.get("tries", 0) + 1
    __import__("safe_json").dump(h, T.HOLD)
    return invite({**h, "usd_bid": h["usd"], "ca": None}, sent, gd, note="место уже освобождено")


OVER, PATIENCE, AGAIN_DAYS, CORE = HERE.parent / "data" / "over_cap.json", 150, 30, 16


def trim(send=True):
    """Зарплаты выше потолка. 14.11.2007: за выход в Высшую лигу игра сама подняла всем зарплаты на 25 %, потолок остался прежним, и прежнее правило
    за минуту уволило троих (Чудука из основы, Прокопюка, Ярюхина) с выплатой $59 тыс. Превышение из-за прибавки по контракту — не наш наём: увольнять
    не за что, новый потолок совет даёт к весне (в 2007: $7 410 → $14 577). Порядок (пользователь): новых не берём → лишних предлагаем клубам, по одному в AGAIN_DAYS → только через PATIENCE дней сверх потолка
    отпускаем одного, и никогда — шестнадцать сильнейших или последнего здорового на позиции."""
    import fmapi
    import money_plan
    import reserves as V
    import search_window
    import transfer_list as TL
    paid, cap = TL.budget()
    if paid <= cap:
        if send:
            OVER.unlink(missing_ok=True)
        return []
    gd, pl = R.squad(reserves=True)
    today = datetime.date.fromisoformat(gd)
    ago = lambda d: (today - datetime.date.fromisoformat(d)).days
    rec = json.load(open(OVER, encoding="utf-8")) if OVER.exists() else {}
    if not rec or ago(rec["since"]) < 0:
        rec = {"since": gd, "last": None}
        if send:
            fmapi.log({"type": "review", "text": f"Зарплаты выше потолка на ${paid - cap:,}", "detail": "никого не увольняем: новых не берём, лишних предлагаем клубам, ждём новый потолок совета"})
    ready = ago(rec["since"]) >= PATIENCE or search_window.market_open(today)
    if not ready or rec["last"] and ago(rec["last"]) < AGAIN_DAYS:      # делать сегодня нечего — состав не перебираем (3,4 с)
        if send:
            json.dump(rec, open(OVER, "w", encoding="utf-8"), ensure_ascii=False)
        return []
    core = {p["name"] for p in sorted(pl, key=lambda p: -p["ca"])[:CORE]}

    def alone(p):
        rest = [q for q in pl if q is not p]
        return any(R.familiarity(p["position_raw"], r) >= 0.9 and sum(R.familiarity(q["position_raw"], r) >= 0.9 and not q.get("injured") and (q.get("age") or 0) >= R.MIN_AGE
                                                                      for q in rest) < V.HEALTHY[r] for r in V.HEALTHY)
    spare = [x for x in losers(pl, gd) if x["name"] not in core and not alone(x["p"])]
    out = []
    if spare and (not rec["last"] or ago(rec["last"]) >= AGAIN_DAYS):
        if ago(rec["since"]) >= PATIENCE:
            x = min(spare, key=lambda x: x["pay"] / max(1, x["wage"]))
            if money_plan.can_spend(cost_usd=x["pay"]):
                out = [x["name"]]
                if send:                              # 12.09.2009, пользователь — и здесь только клубам и в аренду
                    soft_exit({x["name"]})
        elif search_window.market_open(today):
            out = [max(spare, key=lambda x: x["wage"])["name"]]
            if send:
                soft_exit(set(out))
        if out:
            rec["last"] = gd
    if send:
        json.dump(rec, open(OVER, "w", encoding="utf-8"), ensure_ascii=False)
    return out


TRIMMED, GROWN, DEEP = set(), 50, 18                                 # уровень, с которого игрок — запасной, а не юниор; сколько таких оставляем


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    gd, pl = R.squad(reserves=True)
    print("можно отпустить:", [(x["name"], x["wage"], x["pay"], x["loss"]) for x in losers(pl, gd)])
    import search_window
    search_window.is_open = lambda d: True
    print(run(send=False) or "обмен не выгоден или рынок не просмотрен")
