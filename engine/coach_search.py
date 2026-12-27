"""Кого из свободных тренеров нанять: точный расчёт прироста оценок тренировок клуба. Память, без экрана.

  python coach_search.py [сколько нанять=2] [макс. репутация=4000]   → data/coach_search.json

R по категориям — код игры 0xBCCED0; вклад тренера eff = R·(0.5 + доля/200), доля = 100/(число его категорий); оценка клуба по
категории = лучший eff + (база − 10) (0x5A2EE0). Репутация ограничивает цену (staff_special: 3000 → ~$400–800/мес)."""
import itertools
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmmem as M  # noqa: E402
import staff_special as P  # noqa: E402

DATA = HERE.parent / "data"
CATS = ("Strength", "Aerobic", "Goalkeeping", "Tactics", "Ball Control", "Defending", "Attacking", "Shooting", "Set Pieces")
IX = {"gk": 0x1B, "att": 0x22, "def": 0x23, "fit": 0x24, "men": 0x25, "tec": 0x26, "tac": 0x27}


def rating(npd):
    b = M.mem(npd + 0x1C, 0x28)
    a = {k: max(1, min(20, round((b[i] if b[i] <= 100 else 0) / 5))) for k, i in IX.items()}
    return a, (a["fit"] * 5, a["fit"] * 5, a["gk"] * 5, a["tac"] * 5, a["tec"] * 4 + a["men"], a["def"] * 4 + a["tac"],
               a["att"] * 4 + a["tac"], a["tec"] * 4 + a["att"], a["tec"] * 3 + a["men"] + a["att"])


STARS = (30, 50, 70, 90)      # пороги звёзд игры (0x5A2EE0): <30 ★, 50 ★★★, 70 ★★★★, 90 ★★★★★
WEAK, WEAK_COST = 70, 3      # 22.09 (пользователь): балл ниже 4★ стоит втрое


def worth_of(x):
    if x < WEAK:
        return WEAK - WEAK_COST * (WEAK - x)
    return WEAK + 1.5 * (min(x, 90) - WEAK) + 0.5 * max(0, min(x, 100) - 90)      # 4★ → 5★ ценнее, чем 90 → 100


def assign(rs):
    """Лучшее распределение категорий по тренерам: локальный поиск от жадного старта, слабые категории важнее сильных
    (раньше — простая сумма: предлагал Влаховича ради силы 4★→5★, когда атака была на 2★). → (ценность, назначения).
    30.03.2007: один поиск тренеров считал это 658 раз по 0,1 с (полная сумма на каждую пробу) → считаем только двух тренеров, которых
    касается проба, и помним ответы."""
    key = tuple(map(tuple, rs))
    if key not in _ASSIGN:
        if len(_ASSIGN) > 4000:
            _ASSIGN.clear()
        _ASSIGN[key] = _assign(key)
    v, c = _ASSIGN[key]
    return v, list(c)


_ASSIGN = {}


def _assign(rs):
    n, cats = len(rs), range(9)
    w = [[[0.0] * 9] + [[worth_of(r[j] * (0.5 + 0.5 / k)) for j in cats] for k in range(1, 10)] for r in rs]      # тренер → сколько категорий → ценность

    def own(i, js):
        t = w[i][len(js)]
        return sum([t[j] for j in js])
    best = None
    for start in [[max(range(n), key=lambda i: rs[i][j]) for j in cats]] + [[i] * 9 for i in range(n)]:
        c = list(start)
        has = [[j for j in cats if c[j] == i] for i in range(n)]
        val = [own(i, has[i]) for i in range(n)]
        moved = True
        while moved:
            moved = False
            for j in cats:
                for i in range(n):
                    a = c[j]
                    if i != a:
                        ha, hb = [x for x in has[a] if x != j], has[i] + [j]
                        va, vb = own(a, ha), own(i, hb)
                        if va + vb > val[a] + val[i] + 1e-9:
                            has[a], has[i], val[a], val[i], c[j], moved = ha, hb, va, vb, i, True
            for j1, j2 in itertools.combinations(cats, 2):
                a, b = c[j1], c[j2]
                if a != b:
                    ha, hb = [x for x in has[a] if x != j1] + [j2], [x for x in has[b] if x != j2] + [j1]
                    va, vb = own(a, ha), own(b, hb)
                    if va + vb > val[a] + val[b] + 1e-9:
                        has[a], has[b], val[a], val[b], c[j1], c[j2], moved = ha, hb, va, vb, b, a, True
        v = sum(val)
        if best is None or v > best[0]:
            best = (v, c)
    return best


def ours():
    import export_state as E
    M.attach()
    t = M.u32(M.u32(E.find_club("FC Baranovichi") + 0x68))
    p, n = M.u32(t + 0xA4), M.u32(t + 0xA8) & 0xFF
    return [(P.name_of(o), *rating(M.u32(o + 0x2C))) for o in struct.unpack(f"<{n}I", M.mem(p, 4 * n))]


def effs(rs, c):
    k = [c.count(i) for i in range(len(rs))]
    return [round(rs[i][j] * (0.5 + 0.5 / k[i])) for j, i in enumerate(c)]


def OUR_TEAM():
    if not _TEAM:
        import export_state as E
        _TEAM.append(M.u32(M.u32(E.find_club("FC Baranovichi") + 0x68)))
    return _TEAM[0]


_TEAM = []


def candidates(max_rep):
    import scout
    import staff_scout as S
    out, ours_ = [], OUR_TEAM()
    for o in S.free_staff(contracted=True):           # 22.09 (пользователь)
        b = M.try_mem(o, max(0xAC, P.REP + 2))        # одно чтение на человека вместо пяти, сначала дешёвые отсевы
        if not b:
            continue
        npd, t, rep = struct.unpack_from("<I", b, 0x2C)[0], struct.unpack_from("<I", b, 0xA8)[0], struct.unpack_from("<h", b, P.REP)[0]
        if not npd or t == ours_ or not 0 < rep <= max_rep or M.rtti(npd) != ".?AVNON_PLAYING_DATA@@":
            continue
        a, r = rating(npd)
        if max(r) < 60:
            continue
        try:
            nation = M.fm_string(M.u32(o - 0x110 + 0x54) + 0x20)
            out.append({"name": P.name_of(o), "uid": M.u32(o + 0x4C), "nation": nation, "tier": scout.tier(nation), "rep": rep, "attrs": a, "r": r})
        except Exception:
            continue
    return out


def search(hire=2, max_rep=4000, region_bonus=15, top=12):
    """Жадно по одному: прирост суммы оценок; СНГ/регион +region_bonus (пользователь: сговорчивее)."""
    staff, cand = ours(), candidates(max_rep)
    rs = [r for _, _, r in staff]
    v0, c0 = assign(rs)
    steps = []
    for _ in range(hire):
        ranked = []
        for x in cand:
            g = assign(rs + [x["r"]])[0] - v0
            ranked.append((g + (region_bonus if x["tier"] <= 1 else 0), g, x))
        ranked.sort(key=lambda z: -z[0])
        steps.append([{**x, "gain": round(g)} for _, g, x in ranked[:top]])
        rs, cand = rs + [ranked[0][2]["r"]], [x for x in cand if x is not ranked[0][2]]
        v0, _ = assign(rs)
    out = {"now": dict(zip(CATS, effs([r for _, _, r in staff], c0))), "after": dict(zip(CATS, effs(rs, assign(rs)[1]))),
           "staff": [(n, a) for n, a, _ in staff], "steps": steps}
    __import__("safe_json").dump(out, DATA / "coach_search.json")
    return out


SENT = DATA / "coach_sent.json"
BUDGET_SHARE = 1.0        # доля свободного зарплатного бюджета, которую можно раздать тренерам
MAX_REP_FOR_US = 4200      # дороже лимита совета ($2 000) просят почти все с репутацией выше: 4250 → ~$2 200 (22.09)
WANT_BIG = DATA / "coach_want_big.json"      # согласны только за «(very) large contract offer» — решает пользователь
MIN_GAIN = 8      # 12.09 (пользователь): числа, темпа и пауз нет; берём всех, кто
                   # прибавляет штабу ≥ 15 баллов оценок. Зарплата — только лимит совета в самом окне (правило «как ключевой игрок»)


def willing(cand, floor=0):
    """Только те, кто по расчёту самой игры согласен на роль тренера (staff_interest, ~3 мс на человека, без окон)."""
    import staff_interest
    import staff_scout
    objs = {M.u32(o + 0x4C): o for o in staff_scout.free_staff(contracted=True)}
    cand, out = [c for c in cand if c["uid"] in objs], []
    for k in range(0, len(cand), 100):
        part = cand[k:k + 100]
        try:
            marks = staff_interest.interest([objs[c["uid"]] for c in part])
        except Exception:                             # 22.09: один человек из 11 725 роняет расчёт — пропускаем его сотню
            continue
        out += [{**c, "interest": v} for c, v in zip(part, marks) if v > floor]
    return out


NEAR = 1.2       # 22.09 (пользователь): просит до +20 % к
                 # лимиту совета → предлагаем сам лимит; доля согласий не измерена
CHEAP = 1000      # 22.09 (пользователь): $/мес за тренера, когда слабых мест уже нет


COMP_SAVING = 3000       # $, отступные за тренера, пока копим на базу


def buyouts():
    """{uid: отступные $} всех, кто под контрактом: зарплата до конца контракта — из памяти, окно не открываем (12.05.2007)."""
    import datetime
    import export_state as E
    today, out = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE))), {}
    for o in M.objects("FULL_CONTRACT", limit=200000)[0]:
        b = M.try_mem(o, 0x24)
        u = M.try_mem(struct.unpack_from("<I", b, 4)[0] + 0x18, 4) if b else None
        if u:
            w, (d, y) = struct.unpack_from("<i", b, 0x10)[0] * 7.6, struct.unpack_from("<2H", b, 0x20)
            if 1900 < y < 2100:
                end = datetime.date(y, 1, 1) + datetime.timedelta(days=d)
                out[struct.unpack("<I", u)[0]] = round(w * max(0, (end - today).days) / 30.4)
    return out


def recruit(check=12, region_bonus=15):
    """Набор: каждому, кто согласен и по лимиту совета, — предложение; следующий считается уже с учётом отправленных."""
    import datetime
    import re
    import export_state as E
    import fmapi
    import staff_hire as H
    if not __import__("money_plan").can_spend():
        fmapi.log({"type": "decision", "text": "Новых тренеров не нанимаем", "detail": "денег не хватит до весны — см. money_plan"})
        return []
    staff = ours()
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {"offers": [], "no": {}}
    names = {n for n, _, _ in staff}
    age = lambda d: (today - datetime.date.fromisoformat(d)).days
    waiting = [o for o in sent["offers"] if o["name"] not in names and 0 <= age(o["date"]) < 14]
    skip = {u for u, d in sent["no"].items() if 0 <= age(d) < 60} | {str(o["uid"]) for o in sent["offers"] if 0 <= age(o["date"]) < 60}
    # 20.12.2026: «роль не интересует» (менеджеры) не меняется за 60 дней — один профиль открывали ~8 раз; таких — на год
    skip |= {u for u, d in sent.get("never", {}).items() if 0 <= age(d) < 365}
    # 22.09 (пользователь): приглашённых, но не подписавших,
    # раньше считали пришедшими — набор останавливался на обещаниях. Теперь — только тех, кого отправили в этом же проходе.
    # Поэтому приглашённых считаем, только если слабых мест (ниже 4★) без них нет или каждое закрывают двое.
    rs = [r for _, _, r in staff]
    base = effs(rs, assign(rs)[1])
    for o in sorted((o for o in waiting if o.get("r")), key=lambda o: o.get("want") or 0):
        covers = [j for j in range(9) if base[j] < WEAK and o["r"][j] >= WEAK]
        others = [w for w in waiting if w is not o and w.get("r")]
        if all(any(w["r"][j] >= WEAK for w in others) for j in covers):
            rs.append(tuple(o["r"]))
    weak_left = min(effs(rs, assign(rs)[1])) < WEAK
    spend, room = sum(o.get("want") or 0 for o in waiting), None
    fin = M.u32(E.find_club("FC Baranovichi") + 0x118)       # трансферный бюджет, £ → $; вычитаем уже обещанные отступные
    max_comp = struct.unpack("<i", M.mem(fin + 0x30, 4))[0] * 1.9 - sum(o.get("comp") or 0 for o in waiting)
    # 04.10 (пользователь о Кечмане): $12 000 отступных за +4 и +5 баллов, когда не хватает на базу (+2 ко всем девяти категориям) — пока
    # копим на стройку и слабых мест нет, отступные не больше COMP_SAVING
    try:
        short = json.load(open(DATA / "develop.json", encoding="utf-8"))["goal"]["short"]
    except (OSError, ValueError, KeyError, TypeError):
        short = None
    # 19.12.2026 (пользователь): потолок отступных (COMP_SAVING) и сняты; держит только то, что есть на счету и в зарплатном бюджете
    # (BUDGET_SHARE = 1,0), и предел совета в окне контракта — его ставит сама игра
    cand, log, done = [c for c in candidates(MAX_REP_FOR_US) if str(c["uid"]) not in skip], [], []
    save = lambda: __import__("safe_json").dump(sent, SENT)
    # 22.09: запрос зарплаты растёт с репутацией; без этого впереди стояли просившие $2 900, а Ян (атака 19, $300, репутация
    # 1 500) — ниже: его нашёл пользователь, а не скрипт
    # 02.04.2011: штраф rep/50 (до 70 баллов при прибавке 8–12) прятал Славковича (репутация 3500, защита 98, просит $825) за просившими $2 100–15 000:
    # репутация запрос не предсказывает → только при равной пользе
    bonus = lambda c: (0.5 if c["tier"] <= 1 else 0) - c["rep"] / 5000
    v0 = assign(rs)[0]                                # полный расчёт — один раз, дальше пересчитываем только 25 лучших
    now = effs(rs, assign(rs)[1])
    pool = {}                                         # 22.09: лучшие по КАЖДОЙ категории (сумма по всем прятала узких мастеров)
    for j in range(9):
        for c in sorted(cand, key=lambda c: -(c["r"][j] - c["rep"] / 400))[:260]:
            pool[c["uid"]] = c
    cand = willing(list(pool.values()))
    order = sorted(((assign(rs + [c["r"]])[0] - v0 + bonus(c), c) for c in cand), key=lambda x: -x[0])
    # цена не должна прятать полезных: сначала порог пользы, потом дешевизна (Min'ko, оборона +13, стоял за «+5 силы» даром)
    top_gain = max((assign(rs + [c["r"]])[0] - v0 for _, c in order), default=0)
    cand = [c for _, c in order if assign(rs + [c["r"]])[0] - v0 >= MIN_GAIN]
    owe, closed = buyouts() if cand and check else {}, []
    dear = [c for c in cand if owe.get(c["uid"], 0) > 1.2 * max_comp]      # отступные не по карману — видно без окна контракта
    cand = [c for c in cand if c not in dear]
    asked = 0
    while asked < check:
        v0 = assign(rs)[0]
        ranked = sorted(((assign(rs + [c["r"]])[0] - v0, c) for c in cand[:25]), key=lambda x: -(x[0] + bonus(x[1])))
        if not ranked or ranked[0][0] < MIN_GAIN:
            break
        gain, c = ranked[0]
        cand.remove(c)
        try:
            v = H.terms(c["uid"], ["Coach"]).get("roles", {}).get("Coach", {})
        except RuntimeError as e:                     # 02.04.2011: профиль не открывается (Дамашин, Лилли) — это не отказ; год не пробуем, попытку не тратим
            if "не открылся" not in str(e):
                raise
            sent.setdefault("never", {})[str(c["uid"])] = str(today)
            closed.append(c["name"])
            save()
            if len(closed) >= 2 * check:
                break
            continue
        except Exception:
            v = {}
        asked += 1
        # 21.12.2026: 8 месяцев «отправлено 0» — текст игры «X wants $500 per month until …», а искали только «worth $… per month»:
        # запрос не читался → каждый кандидат шёл в «отказ» (Джишкариани $500, Холева $500, Иримия $2 100, Дуюн $2 100 — согласны)
        m = re.search(r"(?:worth|wants|is requesting|is demanding) \$(\d[\d,]*(?:\.\d+)?[KM]?) per month", v.get("top", ""))
        want = H.S.money(m[1]) if m else None
        top = v.get("top", "")
        # 22.09 (пользователь — подтвердилось: 8 из 12 ответили так)
        why = ("роль не интересует (менеджер)" if "no interest in the role" in top else "только за большой контракт"
               if "large contract offer" in top else "отказ: " + (top[:110] or "окно условий пустое"))
        # 20.12.2026: 8 месяцев подряд (11.2013–06.2014) «отправлено 0, проверено 5», причина — просто «отказ»: пишем текст игры, чтобы
        # видеть, за что отказывают (репутация клуба / роль / деньги), и не открывать тех же снова и снова
        if "large contract offer" in top:
            big = json.load(open(WANT_BIG, encoding="utf-8")) if WANT_BIG.exists() else {}
            big[str(c["uid"])] = {"name": c["name"], "nation": c["nation"], "rep": c["rep"], "gain": round(gain), "attrs": c["attrs"], "date": str(today)}
            __import__("safe_json").dump(big, WANT_BIG)
        e0, e1 = effs(rs, assign(rs)[1]), effs(rs + [c["r"]], assign(rs + [c["r"]])[1])
        what = ", ".join(f"{n} {a:.0f}→{b:.0f}" for n, a, b in sorted(zip(CATS, e0, e1), key=lambda z: z[1] - z[2])[:3] if b - a >= 3)
        line = f"{c['name']} ({c['nation']}) [{what}]: " + (f"${want}" if want else why)
        k = re.search(r"compensated with \$([\d,.]+)(K|M)?", v.get("notes", ""))
        comp = float(k[1].replace(",", "")) * {"K": 1e3, "M": 1e6}.get(k[2], 1) if k else 0      # отступные клубу
        if comp:
            line += f", отступные ${comp:,.0f}"
        room = v.get("budget_room") or room
        if want and room and spend + want > room * BUDGET_SHARE:      # все согласятся разом — не выйти за зарплатный бюджет
            line += f" — не влезает: уже обещано ${spend}, свободно ${room}"
            sent["no"][str(c["uid"])] = str(today)
        elif comp > max_comp:
            line += f" — дорого: предел ${max_comp:,.0f}"
            sent["no"][str(c["uid"])] = str(today)
        elif not v.get("interested") or not want or want > (v.get("wage_limit") or 0) * NEAR:
            sent["no"][str(c["uid"])] = str(today)
            if want and want > (v.get("wage_limit") or 0) * NEAR:
                line += f" — выше предела совета ${v.get('wage_limit') or 0:,}"
            if "no interest in the role" in top:
                sent.setdefault("never", {})[str(c["uid"])] = str(today)
        else:
            usd = min(max(round(want * 1.08), want), v["wage_limit"]) if want <= (v.get("wage_limit") or 0) else v["wage_limit"]      # до предела совета
            if "error" not in H.prepare(c["uid"], role="Coach", wage_units=round(usd / H.USD_PER_UNIT)):
                r = H.send_offer(f"Найм тренера: {c['name']} ({c['nation']}) {c['attrs']}, прирост оценок +{gain:.0f}, ~${usd}/мес")
                if not r.get("error"):
                    sent["offers"].append({"name": c["name"], "uid": c["uid"], "date": str(today), "want": want, "comp": comp, "r": list(c["r"])})
                    rs.append(c["r"])
                    spend += want
                    max_comp -= comp
                    done.append(c["name"])
                    line += " — ПРЕДЛОЖЕНИЕ"
        log.append(line)
        print(line, flush=True)
        save()
    if not log:                                       # 16.03.2010: год «проверено 0» без причины выглядел поломкой, а штаб уже 89–95 из 100
        log.append(f"согласны {len(order)}, лучший прибавил бы {top_gain:.0f} при пороге {MIN_GAIN}; отступные не по карману у {len(dear)}; оценки штаба "
                   + ", ".join(f"{n} {e:.0f}" for n, e in zip(CATS, now)))
        tried = 0
    else:
        tried = len(log)
    if closed:
        log.append(f"профиль не открывается, год не пробуем: {', '.join(closed)}")
    fmapi.log({"type": "review", "text": f"Набор тренеров: отправлено {len(done)}, проверено {tried}, в штабе {len(staff)}", "detail": "; ".join(log)[:900]})
    return done


def ensure():
    return recruit()


def others(today):
    """Физио, скауты, ассистент — для пульта (пользователь 27.09). Только память:
    должность — из staff_roles.json, у новичка — по лучшему навыку; экраны не открываем (пульт читает во время прогона)."""
    roles = json.load(open(DATA / "staff_roles.json", encoding="utf-8")) if (DATA / "staff_roles.json").exists() else {}
    sp = json.load(open(DATA / "staff_special_sent.json", encoding="utf-8")) if (DATA / "staff_special_sent.json").exists() else {}
    people = P.club_people()
    names = {n for n, _, _ in people}
    import datetime
    out = []
    for kind, title, role in (("physio", "Физиотерапевт", "Physio"), ("scout", "Скаут", "Scout"), ("assistant", "Ассистент менеджера", "Assistant Manager")):
        mine = []
        for n, a, u in people:
            r = roles.get(str(u), "?")
            if r == "?":                                  # должности ещё не знаем
                r = "Scout" if a["ability"] >= 8 else "Physio" if a["physio"] >= 8 else None
            if r == role:
                sc = 0 if kind == "assistant" else round(P.score(a, kind) * 5)
                mine.append({"name": n, "score": sc, "info": f"лечение {a['physio']}/20" if kind == "physio" else
                             f"оценка навыков {a['ability']}/20, потенциала {a['potential']}/20"})
        o = (sp.get("offers") or {}).get(kind)
        wait = o if o and o["name"] not in names and 0 <= (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(o["date"])).days <= ANSWER_DAYS else None
        out.append({"role": title, "people": sorted(mine, key=lambda m: -m["score"]), "best": max((m["score"] for m in mine), default=None),
                    "waiting": wait and {"name": wait["name"], "want": wait.get("want")}})
    return out


ANSWER_DAYS = 3      # игра отвечает на предложение за 1–3 дня (22→23, 23→25, 25→26.09); дольше — уже отказ, а не «ждём»


def board():
    """Карточка «Тренеры» на пульте (пользователь 22.09) → data/staff_board.json."""
    import datetime
    import export_state as E
    staff = ours()
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {"offers": []}
    today = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    names = {n for n, _, _ in staff}
    age = lambda d: (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(d)).days
    wait = [o for o in sent["offers"] if o.get("r") and o["name"] not in names and 0 <= age(o["date"]) <= ANSWER_DAYS]
    rs = [r for _, _, r in staff]
    later = rs + [tuple(o["r"]) for o in wait]
    c = assign(rs)[1]
    now, after = effs(rs, c), effs(later, assign(later)[1])
    out = {"date": today,
           "categories": [{"name": n, "now": round(now[i]), "after": round(after[i]), "coach": staff[c[i]][0]} for i, n in enumerate(CATS)],
           "waiting": [{"name": o["name"], "date": o["date"], "want": o.get("want"), "r": list(o["r"])} for o in wait]}
    try:
        out["others"] = others(today)
    except Exception as e:
        out["others"], out["others_error"] = [], repr(e)[:150]
    links = [{"what": c["name"], "score": c["now"], "who": c["coach"]} for c in out["categories"]]
    links += [{"what": o["role"], "score": o["best"] or 0, "who": o["people"][0]["name"] if o["people"] else "никого"} for o in out["others"]
              if o["role"] != "Ассистент менеджера"]
    out["weakest"] = sorted(links, key=lambda x: x["score"])[:3]
    __import__("safe_json").dump(out, DATA / "staff_board.json")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) > 1 and sys.argv[1] == "recruit":
        print("ОТПРАВЛЕНО:", recruit(int(sys.argv[2]) if len(sys.argv) > 2 else 12))
        sys.exit(0)
    r = search(*(int(x) for x in sys.argv[1:3]))
    print("наши:", *r["staff"], sep="\n   ")
    print("сейчас (до поправки на базу):", r["now"])
    for i, s in enumerate(r["steps"], 1):
        print(f"-- найм {i}")
        for c in s:
            print(f"   +{c['gain']:3} {c['name']} ({c['nation']}) реп. {c['rep']} {c['attrs']}")
    print("после первых в списках:", r["after"])
