"""Все свободные игроки, согласные идти к нам, — одним опросом игры, без окон (23.09).

Раньше правило проверяло по 10 человек окнами и навсегда вычёркивало отказавших → «кандидатов нет». Теперь интерес каждого
считает сама игра (0x9960F0, staff_interest.player_interest): ~6 000 игроков за ~12 с; ≥ −2000 — обсуждает условия.
Кого берём: белорусов без ограничений, легионеров — только если сильнее слабейшего нашего легионера (в заявке их 4).
  python willing.py — список в data/willing.json"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402

OUT = HERE.parent / "data" / "willing.json"
MIN_INTEREST = -2000
YOUNG, MAX_AGE = 23, 33


def ask(pvs):
    """Интерес списком; битая запись роняет всю пачку → такую пачку делим пополам, пока не останется один."""
    import staff_interest as I
    try:
        return I.player_interest(pvs)
    except Exception:
        if len(pvs) == 1:
            return [None]
        h = len(pvs) // 2
        return ask(pvs[:h]) + ask(pvs[h:])


def sane(pv):
    """Целая запись: команда записи пуста, страна — объект, рождение читается (битые роняют вызов игры)."""
    n = M.u32(pv + 0x128)
    t = M.u32(pv + 0x38)                                 # пусто или настоящая команда (бывший клуб уволенного)
    # 04.02.2014: на время вызова в +0x38 стоит сборная — 3 079 игроков от 130 (Насири 158/195, Тольба 157/188) считались битыми и выпадали из поиска
    return (not t or M.rtti(t) in (".?AVTEAM@@", ".?AVNATIONAL_TEAM@@")) and n > 0x10000 and M.try_mem(n, 4) is not None


def needs(ours, sq):
    """Дыры состава из squad_plan (двадцатка: 11 + 7 замен + 2 молодых): играет не своя позиция или нет замены в линии.
    → {роль: (кто сейчас, его сила, почему)}. Только точечно (пользователь 23.09)."""
    import squad_plan
    out = {}
    for g in squad_plan.plan(sq)["gaps"]:
        have = min((h for r, w, h in ours if r == g["role"]), default=0) if g["who"] else 0
        out.setdefault(g["role"], (g["who"] or "никого", have, g["why"]))
    try:                                                  # вышли в Высшую лигу → позиции, где мы слабее её середины
        import next_league
        for role, v in next_league.weak_slots().items():
            out.setdefault(role, v)
    except Exception as e:
        import fmapi
        fmapi.log({"type": "alert", "text": "Сравнение с Высшей лигой не удалось", "detail": repr(e)[:150]})
    return out


BENCH_PAY = 0.02          # запасному — не больше этой доли потолка зарплат
BENCH = 0.8               # замена: не слабее этой доли медианы состава


def soon(ca, pa, age):
    """Уровень через три года (prospects.future)."""
    import prospects
    return prospects.future(ca, pa, age)


KEY_GAIN = 1.5            # прирост силы основы, с которого берём и на позицию без «дыры»
MIN_TEAM_GAIN = 0.3       # на сколько должна вырасти сила основы (шкала CA/10 на 11 мест), чтобы игрока стоило звать


def team_gain(sq, p):
    """Прирост силы основы, если игрок появится у нас: все здоровы, с лимитом легионеров (пользователь 23.09). 23.09: четверо дали +0.0 — в основу никто не попадал."""
    import rating as R

    # 21.12.2026 (окно 21–28.06.2015: DC с силой +2,6 к нашему давал основе +0,2, а то и −0,6 — все отсеяны): состав выбирался по силе ×
    # мораль/форма/практика (у нас мораль и форма есть, у новичка — нет), а прирост считался по чистой силе — меры разные.
    # Теперь прирост — по той же мере, что и выбор: мораль, форма, практика у всех нейтральны (это временное), а постоянная
    # поправка по нашим матчам (_def_factor: верх/единоборства у защиты, вклад у атаки) — и в выборе, и в сумме
    def power(pl):
        rf, R.recent_form = R.recent_form, (lambda q: 1.0)            # свежая форма (последние 5 матчей) — тоже временное
        try:
            xi, _ = R.pick_442([{**q, "condition": 100.0, "sharp": 100.0, "injured": False, "morale": None, "season": {}, "form": None}
                                for q in pl])
        finally:
            R.recent_form = rf
        return sum(q["scores_ca"][R.SLOTS_442[i]] * R._def_factor(q, R.SLOTS_442[i]) for i, q in enumerate(xi))
    return round(power(sq + [p]) - power(sq), 1)


def depth_power(pl):
    """Средняя сила состава по раскладам травм (squad_register.cover) + вратари: первый играет, второй — когда того нет. Та же мера, что в заявке и при продаже."""
    import squad_register as S
    v = {str(p["ptr"]): p["scores_ca"] for p in pl}
    was, S._AWAY = S._AWAY, {"days": 1, "who": {}}
    try:
        f = S.cover(list(v), v)
    finally:
        S._AWAY = was
    g = sorted((x.get("GK") or 0 for x in v.values()), reverse=True) + [0, 0]
    return None if f is None else f + (1 - S.ABSENT) * g[0] + S.ABSENT * g[1]


def depth_gain(sq, p, base=None):
    """Сколько игрок добавит средней силе с учётом травм. 24.12.2026 (16.04.2014): прирост считали по здоровой основе, и Кресич (ML 152/174) с Неметом (MR 161/172)
    получили 0 и +0,25 при пороге 0,4, а слева у нас один Бат-Эрдэнэ: без него основа слабее на 2,6 пункта. С травмами — +1,2 и +1,4."""
    b = depth_power(sq) if base is None else base
    return team_gain(sq, p) if b is None else round(depth_power([q for q in sq if q["ptr"] != p["ptr"]] + [p]) - b, 2)


def find():
    import rating as R
    import scout as SC
    M.attach()
    gd, sq = R.squad()
    xi, _ = R.pick_442(sq)
    ours = [(R.SLOTS_442[i], p["name"], p["scores_ca"][R.SLOTS_442[i]]) for i, p in enumerate(xi)]
    need = needs(ours, sq)
    cas = sorted(p["ca"] for p in sq)
    median = cas[len(cas) // 2]
    free = R.max_foreign_now() >= 18                     # 16.12: лимита нет → легионера меряем той же меркой, что и своего
    worst_foreign = 0 if free else min((p["ca"] for p in sq if R.is_foreign(p)), default=0)
    # 20.12.2026 (пользователь): 19.07.2013 Луценко (FC 152, свободный, согласен) не прошёл —
    # , хотя Михо (FC) уходит. Замена уходящему — как в market: прирост к основе без уходящих ≥ max(0,3; потеря − 0,5)
    try:
        import market as MK
        gone = MK.leaving(sq, gd)
        sq_left = [p for p in sq if p["name"] not in gone]
        repl_need = max(0.3, round(MK._power(sq) - MK._power(sq_left), 1) - MK.ROUGH) if gone else None
    except Exception:
        gone, sq_left, repl_need = {}, sq, None
    pool = []
    for pv in SC.free_agents():
        ca, pa = struct.unpack("<hh", M.mem(pv + 0x14, 4))
        if 0 < ca <= 200 and (ca >= median - 8 or pa >= median + 25 and ca >= 45) and sane(pv):
            pool.append((pv, ca, pa))
    marks = []
    for k in range(0, len(pool), 200):
        marks += ask([c[0] for c in pool[k:k + 200]])
    out = []
    for (pv, ca, pa), i in zip(pool, marks):
        if i is None or i < MIN_INTEREST:
            continue
        p = R.ES.read_player(pv, gd)
        p["ca"], p["pa"] = ca, pa
        try:
            nation = M.fm_string(M.u32(pv + 0x128) + 0x20)
        except Exception:
            continue
        age = p.get("age") or 99
        s = {r: R.ca_score(p, r) for r in R.ROLE_POS}
        gain, slot, who = max((s[sl] - h, sl, w) for sl, w, h in ours)
        home = nation == R.HOME_NATION
        grow = age <= YOUNG and pa >= median + 25 and soon(ca, pa, age) >= median      # 10.02.2008: Шуцкий, 20 лет, 56/134 — до основы ему лет шесть, а просил $780 в месяц
        # закрывает дыру: позиция родная и он не слабее того, кто там сейчас
        fills = [(round(s[r] - need[r][1], 1), r) for r in need if R.familiarity(p["position_raw"], r) >= 0.9 and s[r] >= need[r][1] - 0.3
                 and (need[r][0] != "никого" or ca >= BENCH * median)]      # пустая скамейка — не повод брать любого: замена от 80 % медианы
        fill = max(fills, default=None)
        repl = None
        if not fill and gone:
            for n_, (r_, _) in gone.items():
                if R.familiarity(p["position_raw"], r_) >= 0.9:
                    p.update(nation=nation, scores_ca=s, scores=dict(s), best=max(s.values()), best_role=max(s, key=s.get))
                    tg_r = team_gain(sq_left, p)
                    if tg_r >= repl_need:
                        repl, fill = n_, (tg_r, r_)
                        need.setdefault(r_, (n_, s[r_], f"замена уходящему {n_}"))
                        break
        if not fill and gain >= 1.0 and slot not in need:      # 25.02.2007: FC 107 и GK 111 пропускались — «дыры» только DL и DC
            p.update(nation=nation, scores_ca=s, scores=dict(s), best=max(s.values()), best_role=max(s, key=s.get))
            if team_gain(sq, p) >= KEY_GAIN:
                need[slot] = (who, next(h for sl, w, h in ours if sl == slot and w == who), "явное усиление основы")
                fill = (round(gain, 1), slot)
        # 21.12.2026: не умеет главного для своей позиции (abilities.KEY) — не кандидат
        if not __import__("abilities").fit(p["attrs"], fill[1] if fill else max(s, key=s.get))[0]:
            continue
        if age > MAX_AGE or (not fill and ((not home and not free and ca < worst_foreign + 8) or ((home or free) and gain < 0.5 and not grow))):
            continue
        tg = None
        if repl:
            tg = fill[0]
        elif fill:
            p.update(nation=nation, scores_ca=s, scores=dict(s), best=max(s.values()), best_role=max(s, key=s.get))
            tg = team_gain(sq, p)
        out.append({"team_gain": tg, "name": p["name"], "uid": struct.unpack("<i", M.mem(pv + 0xEC, 4))[0], "addr": hex(pv), "nation": nation, "age": age,
                    "ca": ca, "pa": pa, "role": max(s, key=s.get), "slot": slot, "replaces": who, "gain": round(gain, 1), "home": home,
                    "interest": i, "replace": repl, "fills": fill[1] if fill else None, "fill_gain": fill[0] if fill else None,
                    "why": f"закрывает дыру {fill[1]} ({need[fill[1]][0]}: {need[fill[1]][2]})" if fill else "усилит состав" if gain >= 0.5 else "на вырост"})
    # польза: прирост к основе + запас роста молодых; свои раньше чужих при равной пользе (лимит легионеров)
    for c in out:
        c["value"] = round(max(c["gain"], 0) + (max(0, c["pa"] - c["ca"]) / 20 + max(0, c["ca"] - median) / 5 if c["age"] <= YOUNG else 0) + (1 if c["home"] else 0), 2)
    out.sort(key=lambda c: (c["fills"] is None, -(c["team_gain"] or 0) if c["fills"] else 0, -c["value"]))   # сначала дыры
    res = {"date": gd, "asked": len(pool), "broken": sum(m is None for m in marks), "agree": sum(m is not None and m >= MIN_INTEREST for m in marks),
           "median": median, "worst_foreign": worst_foreign,
           "needs": {r: f"{w} {h:.1f}: {y}" for r, (w, h, y) in need.items()}, "list": out}
    __import__("safe_json").dump(res, OUT)
    return res


SENT = HERE.parent / "data" / "willing_sent.json"
PER_WEEK, WAIT, RETRY = 2, 14, 90        # предложений за раз; сколько дней ждём ответа; когда спрашивать отказавшего снова


TRIES = 14                                # небогатый клуб: стольких спросить, если не хватает места в зарплатах
ROOM = 700                                # $ в месяц: меньше свободного места — новичку не хватит


def cheap_first(cands, room, cap):
    """Небогатый клуб: свободно мало → четверо лучших, а потом те, кто сильнее наших, но скромнее уровнем: они просят меньше
    (11.03.2006: Муканджо, уровень 70, попросил $375, а свободно осталось $164)."""
    # 21.12.2026: при свободных $442 (11 % потолка) четверо лучших не по карману, а дальше шли по уровню снизу вверх — «слабый просит меньше».
    # Взяли Макеева (65, +1,5 основе) за $441, хотя Бахно (86, +1,5) просил ≈$106 и Фартек (82, +2,5) ≈$231. Запрос называет сама игра
    # (wage_ask) → порядок по пользе: сначала лучший набор на свободные деньги, потом остальные по прибавке основе на доллар
    if room >= 0.5 * cap:
        return cands
    import scout as SC
    import wage_ask as A
    import wage_guess as G
    import contracts as C
    import datetime
    import rating as R
    today = datetime.date.fromisoformat(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
    items = []
    for c in cands:
        if (c["team_gain"] or 0) < MIN_TEAM_GAIN:
            continue                                  # запрос каждого — вызов игры; слабые прибавки sign всё равно пропустит
        try:
            ask = A.ask(SC.by_uid(c["uid"])) or 0      # ровно столько просят в окне: Макеев 465 и $475, Лелюк 367 и $375
        except Exception:
            ask = 0
        if c["fills"] and ask:
            # с разовой выплатой (offer_full_time thrifty): столько он займёт в месячном потолке
            items.append({"c": c, "value": max(0.0, c["team_gain"] or 0), "wage": round(1.03 * G.lowest(ask, today, C.term(c["age"], c.get("pa"), uid=c["uid"]))), "role": c["fills"]})
    first = [x["c"] for x in sorted(G.best_set(items, max(0, room)), key=lambda x: -x["value"])]
    seen = {c["uid"] for c in first}
    rest = sorted((x for x in items if x["c"]["uid"] not in seen), key=lambda x: -x["value"] / max(50, x["wage"]))
    seen |= {x["c"]["uid"] for x in rest}
    return first + [x["c"] for x in rest] + [c for c in cands if c["uid"] not in seen]


FEE_MORE = 1.3            # до 30 % зарплаты закрывает разовая выплата (как в sign: too_dear)


KEEPER_CA, KEEPER_DAYS, KEEPER_AGAIN = 60, 8, 5


URGENT_KEEPER = 300       # $ в месяц: до такого запроса ради вратаря отпускаем лишнего; дороже — ждём


def keeper(send=True):
    """Срочный вратарь. 23.05.2007: Ботвиньев травмирован до 10 июня, второго отпустили в марте — в ворота вышел 16-летний (уровень 31), а поиск ждал
    окна до 21 июня. Нет здорового вратаря от KEEPER_CA ещё KEEPER_DAYS дней → свободный вратарь на короткий контракт, в любой день."""
    import datetime
    import contracts as C
    import fmapi
    import rating as R
    import transfers as T
    gd, pl = R.squad(reserves=True)
    today = datetime.date.fromisoformat(gd)
    fit = lambda p: not p.get("injured") or p.get("out_until") and (datetime.date.fromisoformat(p["out_until"]) - today).days < KEEPER_DAYS
    if any(R.familiarity(p["position_raw"], "GK") >= 0.7 and p["ca"] >= KEEPER_CA and fit(p) for p in pl):
        return []
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    ago = lambda v: (today - datetime.date.fromisoformat(v["date"])).days
    if any(v.get("sent") and v.get("role") == "GK" and 0 <= ago(v) < KEEPER_AGAIN for v in sent.values()):
        return []
    room = T.free_room(json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {})
    import scout as SC
    pool = []                                         # свой отбор: общий (find) отсекает всех слабее медианы состава, а тут годится и скромный
    for pv in SC.free_agents():
        ca = struct.unpack("<h", M.mem(pv + 0x14, 2))[0]
        if not KEEPER_CA <= ca <= 130 or not sane(pv):
            continue
        try:
            q = R.ES.read_player(pv, gd)
        except OSError:                               # человек без имени в базе
            continue
        if R.familiarity(q["position_raw"], "GK") >= 0.9 and 17 <= (q.get("age") or 99) <= 38:
            pool.append((pv, ca, q))
    marks = []
    for k in range(0, len(pool), 200):
        marks += ask([x[0] for x in pool[k:k + 200]])
    c = [{"uid": struct.unpack("<i", M.mem(pv + 0xEC, 4))[0], "name": q["name"], "age": q["age"], "ca": ca, "nation": M.fm_string(M.u32(pv + 0x128) + 0x20)}
         for (pv, ca, q), i in zip(pool, marks) if i is not None and i >= MIN_INTEREST]
    c = [x for x in c if not (str(x["uid"]) in sent and 0 <= ago(sent[str(x["uid"])]) < RETRY)]
    every = c
    c = sorted((x for x in c if not T.too_dear(x["uid"], FEE_MORE * room)), key=lambda x: -x["ca"])
    if not c and every and send:                      # 12.08.2006: согласные есть, места в зарплатах нет → крайний случай, освобождаем
        import wage_ask as A
        asks = [(A.ask(SC.by_uid(x["uid"])) or 9999, x) for x in every]
        near = [a for a in asks if a[0] <= URGENT_KEEPER]
        if near:
            top = max(x["ca"] for _, x in near)
            price, x = min((a for a in near if a[1]["ca"] >= 0.9 * top), key=lambda a: a[0])
            need = max(1, round(price / FEE_MORE - room) + 2)
            gone = __import__("transfer_list").pay_off(urgent=need)
            fmapi.log({"type": "decision" if gone else "alert", "text": f"Срочный вратарь: место под {x['name']} ({x['age']}, уровень {x['ca']}) " + ("освобождаем" if gone else "освободить не вышло"),
                       "detail": f"просит ${price}, свободно ${round(room)}, нужно ещё ${need}; " + (f"отпущены {', '.join(g[0] for g in gone)} — предложение завтра, когда уйдут из ведомости" if gone else "лишних, от которых все отказались, нет")})
            return []
    notes = []
    for x in c[:6]:
        why = f"Срочно вратарь: {x['name']} ({x['age']}, {x['nation']}) — уровень {x['ca']}, здоровых вратарей нет"
        if not send:
            notes.append(why)
            continue
        try:
            o = C.offer_full_time(x["uid"], years=0.5, why=why, good=False, full=False, max_wage=max(300, room))
        except Exception as e:
            o = {"error": f"{type(e).__name__}: {e}"[:120]}
        ok = not o.get("error") and not (o.get("sent") or {}).get("error")
        if str(o.get("error")).startswith(("OSError", "RuntimeError", "LookupError")):      # сбой, а не отказ — не вычёркиваем его на 90 дней
            notes.append(f"{x['name']}: {o['error'][:60]}")
            continue
        sent[str(x["uid"])] = {"name": x["name"], "date": gd, "role": "GK", "sent": ok, "want": o.get("want"), "error": o.get("error")}
        __import__("safe_json").dump(sent, SENT)
        notes.append(f"{x['name']} {x['ca']}: " + (f"предложено ${o.get('want')}" if ok else str(o.get("error"))[:80]))
        if ok:
            break
    fmapi.log({"type": "decision" if notes else "alert", "text": "Срочный вратарь: " + (f"кандидатов {len(c)}" if c else "свободных по карману нет"), "detail": "; ".join(notes)[:500]})
    return notes


HOLE_WAGE = 2300                                    # дороже срочный игрок не стоит, даже с разовой выплатой
HOLE_CA, HOLE_DAYS, HOLE_AGAIN = 66, 10, 4          # ниже какого уровня игрок — не замена; сколько дней терпим; как часто зовём снова


NO_ROOM = 100                 # $ в месяц: меньше — на срочную позицию никого не позвать
_NO_ROOM_SEEN = {}


def holes():
    """Позиции, где на ближайшие дни нет своего здорового игрока: из здоровых собираем лучший состав и смотрим, кто стоит не на своём месте или совсем слаб.
    → [(позиция, кто там сейчас, уровень, сила на этом месте)]"""
    import datetime
    import rating as R
    gd, pl = R.squad()
    today = datetime.date.fromisoformat(gd)
    ready = [p for p in pl if not p.get("injured") or p.get("out_until") and (datetime.date.fromisoformat(p["out_until"]) - today).days <= HOLE_DAYS]
    # 16.02.2008: дырой считалось место, куда «лучший состав» ставил не своего: Мьо Зо Тун (ЦЗ) оказался слева при здоровом Гончаруке (103), и весь рынок
    # ждал левого защитника. Дыра — когда здоровых со своей позицией не хватает на все места сразу (распределяем людей по местам)
    slots = [(i, r) for i, r in enumerate(R.SLOTS_442) if r != "GK"]
    fit = {i: [k for k, p in enumerate(ready) if p["ca"] >= HOLE_CA and R.familiarity(p["position_raw"], r) >= 0.9] for i, r in slots}
    taken = {}

    def place(i, seen):
        for k in fit[i]:
            if k not in seen:
                seen.add(k)
                if k not in taken or place(taken[k], seen):
                    taken[k] = i
                    return True
        return False
    out = []
    for i, role in sorted(slots, key=lambda t: len(fit[t[0]])):
        if not place(i, set()):
            p = max(ready, key=lambda p: (p.get("scores_ca") or p["scores"]).get(role, 0), default=None)
            if p:
                out.append((role, p["name"], p["ca"], (p.get("scores_ca") or p["scores"]).get(role, 0)))
    return out


def urgent(send=True):
    """Срочная замена на пустую позицию (21.07.2007, пользователь): свободный игрок, которому мы по карману.
    Ищем по одному на позицию; клубным игрокам предложения шлёт рынок, здесь — только те, кто придёт сразу."""
    import datetime
    import contracts as C
    import fmapi
    import rating as R
    import scout as SC
    import search_window as SW
    import transfers as T
    gd, pl = R.squad(reserves=True)
    today = datetime.date.fromisoformat(gd)
    empty = holes()
    if not empty or not SW.is_open(today):
        return []
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    club = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    ago = lambda v: (today - datetime.date.fromisoformat(v["date"])).days
    here = {p["name"] for p in pl}
    done = []
    for role, who, level, power in empty:
        if any(v.get("role") == role and v.get("sent") and not v.get("over") and v["name"] not in here and 0 <= ago(v) < HOLE_AGAIN for v in sent.values()):
            continue                                  # уже ждём ответа
        room = T.open_room(club)
        if room < NO_ROOM:                            # 23.12.2026 (новая карьера: «кандидатов 0, свободно $2» по 12 раз в день): места в зарплатах
            last = _NO_ROOM_SEEN.get(role)            # нет — любой кандидат «дорог», поиск впустую. Пишем раз в неделю, место ищут увольнения/продажи
            if last is None or (today - last).days >= 7:
                _NO_ROOM_SEEN[role] = today
                fmapi.log({"type": "review", "text": f"Срочно нужен {role}: сейчас {who} ({level}) — места в зарплатах нет", "detail": f"свободно ${round(room):,}; ищем, когда освободится"})
            continue
        import wage_guess as G
        # 24.07.2007: все просили $975–2 000 при свободных $848 → контракт до 30 ноября, а недостающее — разовой выплатой при подписании (за 18 недель это $2–4 тыс.)
        top = min(HOLE_WAGE, room * (1 + G.FEE_WEEKS / 1.05 / G.weeks(today, 0.5))) if room > 0 else 0
        pool = []
        for pv in SC.free_agents():
            ca = struct.unpack("<h", M.mem(pv + 0x14, 2))[0]
            if not HOLE_CA <= ca <= 130 or not SC.plays(pv, (role,)) or not sane(pv):
                continue
            try:
                q = R.ES.read_player(pv, gd)
            except OSError:
                continue
            if R.familiarity(q["position_raw"], role) >= 0.9 and 18 <= (q.get("age") or 99) <= 35:
                pool.append((pv, ca, q))
        marks = []
        for k in range(0, len(pool), 200):
            marks += ask([x[0] for x in pool[k:k + 200]])
        c = []
        for (pv, ca, q), i in zip(pool, marks):
            uid = struct.unpack("<i", M.mem(pv + 0xEC, 4))[0]
            if i is None or i < MIN_INTEREST or str(uid) in sent and 0 <= ago(sent[str(uid)]) < RETRY or T.too_dear(uid, top):
                continue
            q["ca"] = ca
            if R.ca_score(q, role) < power + 0.5:     # уровень нападающего на фланге ничего не значит — сравниваем силу на этой позиции
                continue
            c.append({"uid": uid, "name": q["name"], "age": q["age"], "ca": ca, "pa": q.get("pa"), "power": R.ca_score(q, role), "nation": M.fm_string(M.u32(pv + 0x128) + 0x20)})
        c.sort(key=lambda x: -x["power"])
        notes = []
        for x in c[:8]:
            why = f"Срочно на позицию {role}: {x['name']} ({x['age']}, {x['nation']}) — уровень {x['ca']}, сейчас там {who} ({level})"
            if not send:
                notes.append(why + f", сила {x['power']:.1f}")
                continue
            try:
                o = C.offer_full_time(x["uid"], years=0.5, why=why, good=False, full=False, max_wage=max(300, round(top)))
            except Exception as e:
                o = {"error": f"{type(e).__name__}: {e}"[:120]}
            if str(o.get("error")).startswith(("OSError", "RuntimeError", "LookupError")):
                notes.append(f"{x['name']}: {o['error'][:60]}")
                continue
            ok = not o.get("error") and not (o.get("sent") or {}).get("error")
            sent[str(x["uid"])] = {"name": x["name"], "date": gd, "role": role, "sent": ok, "want": o.get("want"), "error": o.get("error")}
            __import__("safe_json").dump(sent, SENT)
            notes.append(f"{x['name']} {x['ca']}: " + (f"предложено ${o.get('want')}" if ok else str(o.get("error"))[:80]))
            if ok:
                break
        fmapi.log({"type": "decision" if notes else "alert", "text": f"Срочно нужен {role}: сейчас {who} ({level}), кандидатов {len(c)}", "detail": "; ".join(notes)[:600] or f"свободно ${round(room):,}"})
        done += notes
    return done


def pending(uid, gd):
    """Контракт этому свободному игроку уже предложен (любым правилом), ответа ещё нет. 13.02.2007: Османи за один день позвали дважды — «свободные»
    ($1 575) и «рынок»; второе окно сочло первое отказом и подняло ×1,6 → $2 555 в месяц при запросе $1 445."""
    import datetime
    import transfers as T
    today = datetime.date.fromisoformat(gd)
    for path in (SENT, T.SENT):
        v = (json.load(open(path, encoding="utf-8")) if path.exists() else {}).get(str(uid)) or {}
        if v.get("sent") and not v.get("over") and not v.get("error") and (path == SENT or v.get("free")) and 0 <= (today - datetime.date.fromisoformat(v["date"])).days <= WAIT:
            return True
    return False


def sign(limit=PER_WEEK):
    """Только дыры состава, по одному предложению на дыру (пользователь 23.09, состав 20)."""
    import datetime
    from collections import Counter
    import contracts as C
    import fmapi
    import rating as R
    import money_plan
    # 23.06.2007: зарплаты выше потолка совета → открыли 37 профилей, никому ничего не предложили и всех записали как «уже спрашивали»
    paid, cap = __import__("transfer_list").budget()
    import transfers as _T                           # 02.04.2007: 108 профилей открыли при «свободно $0» — обещанные зарплаты не считались
    paid = max(paid, round(cap - _T.open_room(json.load(open(_T.SENT, encoding="utf-8")) if _T.SENT.exists() else {})))
    if __import__("transfer_list").poor():
        paid += C.star_reserve()                      # сначала полные контракты своим будущим звёздам
    if paid > cap - __import__("transfer_list").scaled(ROOM, 0.04):
        fmapi.log({"type": "review", "text": "Свободных игроков не ищем: нет места в зарплатах",
                   "detail": f"платим ${paid:,} в месяц, совет разрешает ${cap:,}; сначала уходят лишние"})
        return []
    tight = not money_plan.can_spend()
    if tight:
        fmapi.log({"type": "decision", "text": "Денег до весны мало: берём только ключевых", "detail": f"прирост основы от {money_plan.KEY_GAIN}; см. money_plan"})
    r = find()
    today = datetime.date.fromisoformat(r["date"])
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    _, sq = R.squad(mode="fast")
    import value_audit
    every = R.squad(reserves=True)[1]
    foreign = sum(R.is_foreign(p) for p in sq)
    ago = lambda v: (today - datetime.date.fromisoformat(v["date"])).days
    wait = Counter(v["role"] for v in sent.values() if v.get("sent") and 0 <= ago(v) <= WAIT)
    done, notes, skipped = [], [], 0
    poor, tries = __import__("transfer_list").poor(), 0
    SKIP = Counter()                              # 23.12.2026: «подходят 3, предложений 0» без причин — причины пропуска в журнал
    queue = cheap_first(r["list"], cap - paid, cap) if poor else r["list"]
    for c in queue:
        old = sent.get(str(c["uid"]))
        if len(done) >= limit:
            break
        hole_empty = c["fills"] and r["needs"][c["fills"]].startswith("никого")       # нет замены в линии — берём и без прироста
        if not hole_empty and (c["team_gain"] or 0) < MIN_TEAM_GAIN:
            SKIP[f"прирост < {MIN_TEAM_GAIN}"] += 1
            continue
        # 09.07.2010: пятый вратарь Гыржоабэ (сила 9,7 против 13,5 и 13,3 у своих) взят в «дыру», которой не было. Кто основу не усиливает, а своих
        # сильнее него на этом месте хватает и сейчас, и на потолке, — не нужен, какой бы ни была причина
        if (c["team_gain"] or 0) < MIN_TEAM_GAIN and value_audit.crowded(every, c["fills"] or c["role"], c["ca"], c["pa"],
                                                                         R.ca_score(R.ES.read_player(__import__("scout").by_uid(c["uid"]), r["date"]) | {"ca": c["ca"]}, c["fills"] or c["role"])):
            SKIP["своих на этом месте хватает"] += 1
            continue
        # 21.12.2026: Бабич (с 07.01.2014), Адейе, Седлак — «профиль не открылся» на каждом проходе (призраки ушедших из футбола?);
        # такие — через 180 дней
        if old and "не открылся" in str(old.get("error") or "") and 0 <= ago(old) < 180:
            SKIP["профиль не открывался"] += 1
            continue
        if pending(c["uid"], r["date"]):
            SKIP["контракт уже предложен"] += 1
            continue
        if (old and 0 <= ago(old) < RETRY) or not c["fills"] or wait[c["fills"]] >= 1 or (not c["home"] and foreign >= R.max_foreign_now() + 1 and (c["team_gain"] or 0) < KEY_GAIN):      # 16.12: явно сильнее основы — берём и сверх пяти, лишнего продадим
            SKIP["звали недавно" if old and 0 <= ago(old) < RETRY else "позиция занята/ждём ответа" if c["fills"] else "нет места в составе"] += 1
            continue
        if tight and not money_plan.can_spend(gain=c["team_gain"] or 0):
            SKIP["план денег"] += 1
            continue
        if poor and _T.too_dear(c["uid"], 1.3 * max(0, cap - paid)):      # по прошлому запросу или по оценке — профиль не открываем (разовая выплата даёт до 30 %)
            skipped += 1
            continue
        why = (f"Подписание: {c['role']} {c['name']} ({c['age']}, {c['nation']}) — уровень {c['ca']}, потолок {c['pa']}, {c['why']}")
        try:
            # 01.04.2007: Кожухарь (17 лет, уровень 50) получил предложение $836 — «заполнил дыру»; запасному столько не платят
            top = None if not poor else 150 + 500 * max(0, c["team_gain"] or 0) + (400 if c["age"] <= YOUNG and c["pa"] >= 115 else 0)
            if top is None and (c["team_gain"] or 0) < MIN_TEAM_GAIN and not (c["age"] <= YOUNG and c["pa"] >= 115):
                top = BENCH_PAY * cap                 # 12.02.2008: запасному Самойлову (32 года, 76) предложили $1 335 — больше, чем игрокам основы
            if top is None:
                # 28.08.2008: у небогатого клуба потолка не было вовсе — Тимралиев (20, уровень 82, «закрывает дыру MC») подписан 01.03.2008
                # за $2 100 в месяц, больше Османи до повышения; через полгода — на трансфер. Как у покупок: 900 + 800 за пункт прироста
                # основы или 80 % рыночной зарплаты его уровня (market.wage_cap)
                import market as _K
                top = _K.wage_cap({"ca": c["ca"], "team_gain": c["team_gain"] or 0, "replace": None})
            star = (c["team_gain"] or 0) >= 4 or c["age"] <= YOUNG and c["pa"] >= 115      # хороших — на полный контракт, остальных — как просят
            o = C.offer_full_time(c["uid"], years=C.term(c["age"], c.get("pa"), uid=c["uid"]), why=why, good=True, full=star, max_wage=top, thrifty=poor)
            if star and o.get("over_budget"):         # полный не помещается в потолок → хотя бы частичный
                o = C.offer_full_time(c["uid"], years=C.term(c["age"], c.get("pa"), uid=c["uid"]), why=why, good=True, full=False, max_wage=top, thrifty=poor)
        except Exception as e:
            o = {"error": f"{type(e).__name__}: {e}"[:120]}
        if o.get("over_budget"):                      # предложения не было — не отмечаем, остальным тоже не хватит
            if poor and tries < TRIES:                # 06.03.2006: у бедного клуба следующий может просить вдвое меньше
                tries += 1
                notes.append(f"{c['name']}: просит ${o.get('want') or '?'}, {str(o.get('error'))[:70]}")
                continue
            notes.append(f"{c['name']}: нет места в зарплатах, остальных не спрашиваем")
            break
        ok = not o.get("error") and not (o.get("sent") or {}).get("error")
        sent[str(c["uid"])] = {"name": c["name"], "date": r["date"], "role": c["fills"] or c["role"], "sent": ok, "want": o.get("want"), "error": o.get("error")}
        __import__("safe_json").dump(sent, SENT)
        notes.append(f"{c['name']}: " + (f"предложено ${o.get('want')}/мес" if ok else str(o.get("error") or o.get("sent"))[:100]))
        if ok:
            wait[c["fills"] or c["role"]] += 1
            foreign += not c["home"]
            done.append(c["name"])
    fmapi.log({"type": "review", "text": f"Свободные игроки: опрошено {r['asked']}, согласны {r['agree']}, подходят {len(r['list'])}, не по карману {skipped}, предложений {len(done)}",
               "detail": ("пропуски: " + ", ".join(f"{k} ×{v}" for k, v in SKIP.most_common()) + " | " if SKIP else "") + "; ".join(notes)[:600]})
    return done



if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "sign" in sys.argv:
        print("отправлено", sign())
        sys.exit()
    r = find()
    print({k: v for k, v in r.items() if k != "list"}, "подходят", len(r["list"]))
    for c in r["list"][:30]:
        print(c["value"], c["name"], c["nation"], c["age"], f"ур {c['ca']} пот {c['pa']}", c["role"], f"{c['slot']} +{c['gain']} вместо {c['replaces']}", c["why"], c["interest"])
