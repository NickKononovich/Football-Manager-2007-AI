"""Что на кону: даёт ли нам что-то ничья. 12.11.2006, последний тур: 3-е место, «Звезда» на очко впереди, выходят двое — нужна была только победа,
а скрипт при 1:1 на 76′ «берёг очко». Третье место, до Высшей лиги не хватило очка.
Остаток чемпионата разыгрываем SIMS раз (голы по forecast_fit): вероятность цели при нашей победе, ничьей и поражении сегодня.
  python stakes.py 2006-11-12   — проверка на сыгранном дне (остальные матчи считаем ещё не сыгранными)"""
import collections
import datetime
import json
import random
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402

DATA = HERE.parent / "data"
US, SIMS, ROUNDS = "Baranovichi", 3000, 8          # считаем, когда до конца не больше ROUNDS туров: раньше любое очко одинаково дорого
PLACES = {"BLR_FIRST": [2], "BLR_HIGHEST": [1, 2, 3, -2]}      # выход; титул, места в Европу; −2 — не попасть в двойку последних
# 27.08.2012, «Локомотив» 0:0: целью взято первое место (победа 5 %, ничья 1 %) → «нужна только победа», с 12-й минуты вперёд, с 80-й ва-банк, а тройка
# (26 % против 12 %) ничью ценила. Цель — та, на которую сегодняшний матч влияет сильнее всего: вес × (шанс при победе − шанс при поражении)
WEIGHT = {1: 2.0, 2: 1.2, 3: 1.0, -2: 3.0}
MARGIN = 0.05                                      # второй мяч прибавляет к цели от 5 % — ведя в один, не отступаем
MUST, ENOUGH = 0.40, 0.85                          # ничья даёт меньше этой доли того, что победа → только победа; больше этой → ничья устраивает


def left(comp, today):
    """Несыгранные матчи лиги с сегодняшнего дня: [(хозяева, гости, дата)]."""
    import fixtures as F
    out = set()
    for o in M.steady("FIXTURE", limit=300000)[0]:
        if M.rtti(o) != ".?AVFIXTURE@@":
            continue
        b = M.mem(o, 0x44)
        c = struct.unpack_from("<I", b, 8)[0]
        if (M.rtti(c) or "").replace(".?AV", "").rstrip("@") != comp or b[0x20] != 0xFF and b[0x2C] != 0xFF:
            continue
        d, y = struct.unpack_from("<HH", b, 0x3C)
        when = (datetime.date(y, 1, 1) + datetime.timedelta(days=d)).isoformat()
        if when >= today:
            out.add((F.team_name(struct.unpack_from("<I", b, 0x1C)[0]), F.team_name(struct.unpack_from("<I", b, 0x28)[0]), when))
    return sorted(out, key=lambda x: x[2])


def chances(played, todo, today, seed=1):
    """{исход: {место: вероятность}} и число туров до конца."""
    import forecast_fit as X
    par = json.load(open(DATA / "forecast_fit.json", encoding="utf-8"))["par"]
    s, base = X.table(played, par), collections.defaultdict(lambda: [0, 0])
    for r in played:
        d = r["hg"] - r["ag"]
        base[r["home"]][0] += 3 if d > 0 else d == 0
        base[r["away"]][0] += 3 if d < 0 else d == 0
        base[r["home"]][1] += d
        base[r["away"]][1] -= d
    ours = next((x for x in todo if x[2] == today and US in x[:2]), None)
    if not ours:
        return None, 0
    rng, rest = random.Random(seed), [(h, a, X.expect(s, {}, h, a, par)) for h, a, d in todo if (h, a, d) != ours]
    clubs = sorted({c for x in todo for c in x[:2]} | set(base))

    def goals(m):
        import math
        k, p, t = 0, 1.0, math.exp(-m)
        while True:
            p *= rng.random()
            if p <= t:
                return k
            k += 1
    sims = []
    for _ in range(SIMS):
        t = {c: list(base[c]) for c in clubs}
        for h, a, (u, v) in rest:
            d = goals(u) - goals(v)
            t[h][0] += 3 if d > 0 else d == 0
            t[a][0] += 3 if d < 0 else d == 0
            t[h][1] += d
            t[a][1] -= d
        sims.append(t)
    opp, out = ours[1] if ours[0] == US else ours[0], {}
    for name, pu, po, g in (("win", 3, 0, 1), ("win2", 3, 0, 2), ("draw", 1, 1, 0), ("lose", 0, 3, -1)):      # win2 — победа в два мяча (18.12.2026)
        place = collections.Counter()
        for t in sims:
            me, him = (t[US][0] + pu, t[US][1] + g), (t[opp][0] + po, t[opp][1] - g)
            place[1 + sum((him if c == opp else tuple(v)) > me for c, v in t.items() if c != US)] += 1
        out[name] = {k: v / SIMS for k, v in place.items()}
    return out, max(sum(US in x[:2] for x in todo), 1)


GROUP_PLACES = {"EUR_CHAMPIONS_LEAGUE": [2, 3, 1], "EUR_UEFA_CUP": [3, 1]}      # выход из группы; в ЛЧ третье место — Кубок УЕФА; выход решён — первое место.
# 14.12.2011, «Барселона» 2:1: выход был обеспечен, и матч «ничего не решал», а победа дала первое место: в 1/16 соперник слабее, ответный матч дома
GOALS, HOME_ADV, PCT = 1.3, 0.35, 0.033          # средние голы команды; поле; голов разницы за 1 % уровня состава (как в prep: −21 % → −0,7)


def group():
    """Группа еврокубка, где мы играем: (класс турнира, {команда: [очки, разница, забито, сыграно]}) или None."""
    import export_state as E
    L = E.L
    club = E.find_club("FC Baranovichi")
    mine = M.u32(M.u32(club + L.CLUB["teams"] + 4))
    for s in M.steady("LEAGUE_STAGE")[0]:
        try:
            comp = (M.rtti(M.u32(s + L.LEAGUE_STAGE["comp"])) or "").replace(".?AV", "").rstrip("@")
            n, rows = M.u32(s + L.LEAGUE_STAGE["count"]) & 0xFF, M.u32(s + L.LEAGUE_STAGE["rows"])
            if not comp.startswith("EUR_") or not 3 <= n <= 8:
                continue
            t = {}
            for i in range(n):
                r = M.mem(rows + i * L.TABLE_ROW_SIZE, L.TABLE_ROW_SIZE)
                x = E.read_block(r, L.TABLE_BLOCKS["total"])
                t[struct.unpack_from("<I", r, 0)[0]] = [x["pts"], x["gf"] - x["ga"], x["gf"], x["p"]]
        except OSError:
            continue
        if mine in t:
            return comp, mine, t
    return None


def group_need(today):
    """10.12.2009 («Удинезе», 1 очко после трёх матчей): таблицу группы скрипт не знал. То же, что need(), — для группы еврокубка."""
    import opponent
    g = group()
    if not g:
        return None
    comp, mine, base = g
    todo = {}
    for o in M.steady("FIXTURE", limit=300000)[0]:
        if M.rtti(o) != ".?AVFIXTURE@@":
            continue
        b = M.mem(o, 0x44)
        h, a = struct.unpack_from("<I", b, 0x1C)[0], struct.unpack_from("<I", b, 0x28)[0]
        if h not in base or a not in base or b[0x20] != 0xFF and b[0x2C] != 0xFF:
            continue
        if (M.rtti(struct.unpack_from("<I", b, 8)[0]) or "").replace(".?AV", "").rstrip("@") != comp:
            continue
        d, y = struct.unpack_from("<HH", b, 0x3C)
        when = (datetime.date(y, 1, 1) + datetime.timedelta(days=d)).isoformat()
        if when >= today:
            todo[h, a] = when
    ours = next((k for k, v in todo.items() if v == today and mine in k), None)
    if not ours:
        return None
    ca = {t: opponent.team_ca(t) or 0 for t in base}
    import math
    rng = random.Random(1)

    def goals(m):
        k, p, t = 0, rng.random(), math.exp(-m)
        while p > t:
            k, p = k + 1, p * rng.random()
        return k

    def add(t, h, a, u, v):
        for c, x, y in ((h, u, v), (a, v, u)):
            t[c][0] += 3 if x > y else x == y
            t[c][1] += x - y
            t[c][2] += x
    try:
        edge = __import__("prep").euro_edge()                # 03.10.2013: в еврокубках играем лучше, чем обещает уровень состава
    except Exception:
        edge = 0.0
    sims = []
    for _ in range(SIMS):
        t = {c: v[:3] for c, v in base.items()}
        for h, a in todo:
            if (h, a) != ours:
                diff = HOME_ADV + (PCT * max(-60, min(60, 100 * (ca[h] - ca[a]) / ca[a])) if ca[h] and ca[a] else 0) + (edge if h == mine else -edge if a == mine else 0)
                add(t, h, a, goals(max(0.2, GOALS + diff / 2)), goals(max(0.2, GOALS - diff / 2)))
        sims.append(t)
    ch = {}
    for name, u, v in (("win", 1, 0), ("win2", 2, 0), ("draw", 1, 1), ("lose", 0, 1), (3, 3, 0), (4, 4, 0), (5, 5, 0), (6, 6, 0)):
        place = collections.Counter()
        for t in sims:
            t = {c: list(x) for c, x in t.items()}
            add(t, *ours, *((u, v) if ours[0] == mine else (v, u)))
            place[1 + sum(x > t[mine] for c, x in t.items() if c != mine)] += 1
        ch[name] = {k: v / SIMS for k, v in place.items()}
    rounds = sum(mine in k for k in todo)
    upto = lambda o, k: sum(v for p, v in ch[o].items() if p <= k)
    goal = next((k for k in GROUP_PLACES.get(comp, [2]) if 0.03 <= upto("win2", k) and upto("lose", k) <= 0.97), None)
    # 10.12.2009: выводила только победа 5:0 — вели 3:0 с 70′ и берегли основу. need_by — с какой разницы цель становится вероятной
    last = goal or max(GROUP_PLACES.get(comp, [2]))
    by = next((m for m, o in ((1, "win"), (2, "win2"), (3, 3), (4, 4), (5, 5), (6, 6)) if upto(o, last) >= 0.5), None)
    if goal is None:
        return {"must_win": False, "draw_ok": False, "need_margin": False, "margin": 0, "goal": None, "win": 0, "draw": 0, "lose": 0, "rounds": rounds,
                "need_by": by if upto("lose", last) < 0.5 else None,
                "why": f"группа (очков {base[mine][0]}, матчей осталось {rounds}): " + (f"выводит только победа в {by} и больше" if by and upto("lose", last) < 0.5 else "сегодня уже ничего не решается")}
    return {"need_by": by} | _verdict(*(upto(o, goal) for o in ("win", "win2", "draw", "lose")), "группа: занять первое место" if goal == 1 else f"группа: войти в {goal} лучших", goal, rounds)


def _verdict(w, w2, d, l, name, goal, rounds):
    must = d < MUST * w
    ok = d >= ENOUGH * w and l < 0.8 * d
    margin = round(w2 - w, 3)
    more = margin >= MARGIN and margin >= 0.5 * (w - d)
    return {"must_win": must, "draw_ok": ok and not must, "need_margin": more and not ok, "margin": margin, "goal": goal, "win": round(w, 2), "draw": round(d, 2), "lose": round(l, 2), "rounds": rounds,
            "why": f"цель — {name}: победа {w:.0%} (в два мяча {w2:.0%}), ничья {d:.0%}, поражение {l:.0%}; до конца туров {rounds}"}


SETTLED = {"v": False}       # последний need(): None, потому что в лиге всё решено (а не потому что рано считать)


def settled(day, today=None):
    """Матч лиги day уже ничего не решает: место от него не зависит (02.10.2011: 51 очко против 34 за 4 тура до конца)."""
    SETTLED["v"] = False
    import fixtures
    f = next((x for x in fixtures.fixtures() if str(x["date"]) == str(day)), None)
    if not f or f["comp"] not in PLACES:
        return False
    need(str(day), todo=left(f["comp"], str(today or day)))
    return SETTLED["v"]


def need(today=None, played=None, todo=None):
    """→ {"must_win", "draw_ok", "goal", "win", "draw", "lose", "rounds", "why"} или None (рано, кубок, не лига)."""
    import export_state as E
    import results
    today = today or E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    if played is None and todo is None:
        import fixtures
        if any(str(f["date"]) == today and f["comp"].startswith("EUR_") for f in fixtures.fixtures()):
            return group_need(today)                  # отборочные и плей-офф — не группа: None, там решает сумма двух матчей (prep.first_leg)
    everything = results.results() if played is None else played
    mine = [r for r in everything if r["date"][:4] == today[:4] and US in (r["home"], r["away"])]
    if not mine:
        return None
    comp = mine[-1]["comp"]
    league = [r for r in everything if r["comp"] == comp and r["date"][:4] == today[:4]]
    done = [r for r in league if r["date"] < today]
    todo = left(comp, today) if todo is None else todo
    # 17.10.2010: Шахтёр сыграл сегодня раньше нас, а FIXTURE ещё «не сыгран» — в прогнозе на 19 и 24.10 победа посчитана дважды (91 % → 72 %)
    ready = {(r["home"], r["away"], r["date"]) for r in done}
    todo = [x for x in todo if tuple(x) not in ready]
    if not any(x[2] == today and US in x[:2] for x in todo) or sum(US in x[:2] for x in todo) > ROUNDS:
        return None
    ch, rounds = chances(done, todo, today)
    n = len({c for x in league for c in (x["home"], x["away"])})
    upto = lambda o, k: sum(v for p, v in ch[o].items() if p <= (k if k > 0 else n + k))
    fit = [k for k in PLACES[comp] if 0.03 <= upto("win", k) and upto("lose", k) <= 0.97]
    goal = max(fit, key=lambda k: WEIGHT.get(k, 1.0) * (upto("win", k) - upto("lose", k)), default=None)
    SETTLED["v"] = goal is None
    if goal is None:
        return None
    w, d, l = (upto(o, goal) for o in ("win", "draw", "lose"))
    name = f"войти в {goal} лучших" if goal > 1 else "стать первыми" if goal == 1 else "не вылететь"
    must = d < MUST * w
    ok = d >= ENOUGH * w and l < 0.8 * d
    # 18.12.2026 (пользователь): разница мячей решает места при равных очках
    # (сравнение (очки, разница) выше). Второй мяч стоит шанса — ведя в один, не отступаем, если прибавка к цели не меньше MARGIN
    # и не меньше половины того, что теряем, упустив победу в ничью
    w2 = upto("win2", goal)
    margin = round(w2 - w, 3)
    more = margin >= MARGIN and margin >= 0.5 * (w - d)
    return {"must_win": must, "draw_ok": ok and not must, "need_margin": more and not ok, "margin": margin, "goal": goal, "win": round(w, 2), "draw": round(d, 2), "lose": round(l, 2), "rounds": rounds,
            "why": f"цель — {name}: победа {w:.0%} (в два мяча {w2:.0%}), ничья {d:.0%}, поражение {l:.0%}; до конца туров {rounds}"}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    import results
    R_ = results.results()
    days = sys.argv[1:] or sorted({r["date"] for r in R_ if US in (r["home"], r["away"])})[-8:]
    for day in days:
        comp = next(r["comp"] for r in R_ if r["date"] == day and US in (r["home"], r["away"]))
        todo = [(r["home"], r["away"], r["date"]) for r in R_ if r["comp"] == comp and r["date"] >= day and r["date"][:4] == day[:4]]
        x = need(day, R_, todo)
        print(day, ("ТОЛЬКО ПОБЕДА" if x["must_win"] else "ничья устраивает" if x["draw_ok"] else "обычно") + " | " + x["why"] if x else "рано")
