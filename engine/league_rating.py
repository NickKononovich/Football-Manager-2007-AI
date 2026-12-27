"""Мод M1: рейтинг лиги страны растёт и падает от результатов её клубов в еврокубках (пользователь 15.12).

  python league_rating.py          — показать: рейтинг сейчас, какой заслужен по коэффициенту, что изменится
  python league_rating.py apply    — раз в год (после 1 июля) сдвинуть рейтинг каждой страны Европы на шаг к заслуженному

Игра сама: NATION+0xE7 (1..20) только +1 за победу/финал в еврокубке сильнее лиги (0x811B60, 0x812C30) и никогда не вниз.
Мера успеха — таблица самой игры: коэффициенты УЕФА страны, NATION+0x194 → float по сезонам (старые → новые, последний — текущий),
+0x198 — сколько. Заслуженный рейтинг — по зависимости «сумма 5 сезонов → рейтинг», снятой со ВСЕЙ Европы на старте (data/
league_curve.json): так мод не выдумывает шкалу, а продолжает ту, что заложили авторы базы. Шаг — не больше 1 в год, в обе стороны,
одинаково для всех стран. Собственный рост игры (+1 за победу в еврокубке) входит в тот же шаг: за год всего не больше 1 (year_start)."""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402

DATA = HERE.parent / "data"
CURVE, LOG = DATA / "league_curve.json", DATA / "league_rating.json"
RATING, COEF, COUNT = 0xE7, 0x194, 0x198
STEP = 1


_NAT = {"pid": None, "all": []}


def nations():
    """{страна: {ptr, rating, coef [по сезонам], total за 5 последних завершённых}} — только те, у кого есть коэффициенты."""
    out = {}
    if _NAT["pid"] != M._pid or not _NAT["all"]:      # страны в памяти не переезжают — ищем один раз за прогон
        _NAT.update(pid=M._pid, all=M.objects("NATION")[0])
    for o in _NAT["all"]:
        if M.rtti(o) != ".?AVNATION@@":
            continue
        try:
            n, d, name = M.mem(o + COUNT, 1)[0], M.u32(o + COEF), M.fm_string(o + 0x20)
            if not 2 <= n <= 30 or d < 0x10000 or not name or name in out:
                continue
            c = [round(x, 3) for x in struct.unpack(f"<{n}f", M.mem(d, 4 * n))]
        except Exception:
            continue
        if all(0 <= x < 60 for x in c):
            out[name] = {"ptr": o, "rating": M.mem(o + RATING, 1)[0], "coef": c, "total": round(sum(c[:-1][-5:]), 3)}
    return out


def fit(ns):
    """Рейтинг = a + b·сумма^p по всем странам Европы; p подбирается перебором (логарифм насыщался: с очками Испании вышло бы 16)."""
    best = None
    for p in [x / 20 for x in range(4, 21)]:
        pts = [(v["total"] ** p, v["rating"]) for v in ns.values()]
        mx, my = sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)
        b = sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)
        a = my - b * mx
        sq = sum((a + b * x - y) ** 2 for x, y in pts)
        err = sum(abs(a + b * x - y) for x, y in pts) / len(pts)
        if best is None or sq < best[0]:
            best = (sq, {"a": round(a, 4), "b": round(b, 4), "p": p, "countries": len(pts), "mean_error": round(err, 2)})
    return best[1]


def line(total, c):
    return c["a"] + c["b"] * total ** c["p"]


# 22.12.2026 (пользователь): шкала вместо снятой с базы — 4 + 16·√(сумма / 83,2); 83,2 — сумма лидера (Англия, 07.2009). Страны ложатся почти поровну:
# до 6 / 7–9 / 10–13 / 14–20 = 9 / 14 / 18 / 12 (было 24 / 12 / 10 / 7). Порядок стран не меняется, шаг прежний — не больше 1 в год.
EVEN = {"a": 4.0, "b": round(16 / 83.186 ** 0.5, 4), "p": 0.5, "mean_error": 0.0}


def curve(ns):
    if EVEN:
        return {**EVEN, "countries": len(ns), "offset": {}}
    if CURVE.exists():
        return json.load(open(CURVE, encoding="utf-8"))
    c = fit(ns)
    # отклонение страны от общей линии на старте сохраняем: мод двигает рейтинг от ИЗМЕНЕНИЯ результатов, а не сразу «поправляет» всех
    c["offset"] = {n: round(v["rating"] - line(v["total"], c), 3) for n, v in ns.items()}
    __import__("safe_json").dump(c, CURVE)
    return c


def levels():
    """Сколько очков за 5 сезонов нужно для каждого рейтинга (23.12.2026, пользователь):
    up — с таким итогом рейтинг поднимут до n, keep — если итог не больше, рейтинг n снизят. Память игры не нужна."""
    need = lambda x: round((max(0.0, x - EVEN["a"]) / EVEN["b"]) ** (1 / EVEN["p"]), 2)
    return [{"n": n, "up": need(n - 0.25) if n > EVEN["a"] else 0, "keep": need(n - 0.75) if n > EVEN["a"] else None} for n in range(int(EVEN["a"]), 21)]


def deserved(name, v, c):
    # 23.12.2026 (пользователь): без поправки страны — рейтинг у всех только по очкам УЕФА (линия по всей Европе)
    return max(1, min(20, line(v["total"], c) + (0 if FAIR else c["offset"].get(name, 0))))


IT_FILE, IT_WIN = DATA / "intertoto_points.json", 0.5           # победа в Интертото — половина победы в отборе (та даёт стране 1), ничья — четверть


def intertoto():
    """22.12.2026 (пользователь): очки Интертото по странам — только для рейтинга лиг, места в
    еврокубках игра по-прежнему раздаёт по своей таблице. Из результатов в памяти: победа 0,5, ничья 0,25, делим на число клубов страны в ЛЧ,
    Кубке УЕФА и Интертото за тот сезон. Память хранит матчи около полутора лет — итоги складываем в data/intertoto_points.json. → {год: {страна: очки}}"""
    old = json.load(open(IT_FILE, encoding="utf-8")) if IT_FILE.exists() else {}
    nat, comp, seen, clubs = {}, {}, {}, {}

    def nation(t):
        if t not in nat:
            try:
                nat[t] = M.fm_string(M.u32(M.u32(t + 0x38) + 0xDC) + 0x20)
            except Exception:
                nat[t] = None
        return nat[t]
    for o in M.steady("RESULT", limit=300000)[0]:
        try:
            d = M.mem(o, 0x94)
            p = struct.unpack_from("<I", d, 8)[0]
            if p not in comp:
                comp[p] = (M.rtti(p) or "").replace(".?AV", "").rstrip("@")
            if comp[p] not in ("EUR_INTERTOTO_CUP", "EUR_UEFA_CUP", "EUR_CHAMPIONS_LEAGUE"):
                continue
            h, a = struct.unpack_from("<I", d, 0x1C)[0], struct.unpack_from("<I", d, 0x28)[0]
            day, year = struct.unpack_from("<HH", d, 0x3C)
        except Exception:
            continue
        season = str(year if day >= 165 else year - 1)            # с середины июня — новый сезон
        for t in (h, a):
            clubs.setdefault((season, nation(t)), set()).add(t)
        if comp[p] == "EUR_INTERTOTO_CUP":
            seen[(season, day, h, a)] = struct.unpack_from("b", d, 0x88)[0], struct.unpack_from("b", d, 0x8E)[0]
    new, games = {}, {}
    for (season, _, h, a), (x, y) in seen.items():
        games[season] = games.get(season, 0) + 1
        for t, w in ((h, x > y), (a, y > x)):
            n = nation(t)
            if n:
                got = IT_WIN if w else IT_WIN / 2 if x == y else 0.0
                new.setdefault(season, {}).setdefault(n, 0.0)
                new[season][n] += got / len(clubs[(season, n)])
    for season, rows in new.items():
        if games[season] >= (old.get(season) or {}).get("games", 0):          # матчи уже выпали из памяти — оставляем записанное
            old[season] = {"games": games[season], "points": {n: round(v, 3) for n, v in sorted(rows.items()) if v}}
    __import__("safe_json").dump(old, IT_FILE)
    return {y: r["points"] for y, r in old.items()}


def intertoto_sum():
    """{страна: очки Интертото за те же 5 закрытых сезонов, что и сумма УЕФА} — из файла, память не трогаем."""
    import export_state as E
    if not IT_FILE.exists():
        return {}
    d = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    last = d.year - 1 if (d.month, d.day) >= (6, 15) else d.year - 2          # сезон закрывается 15 июня
    out = {}
    for y, r in json.load(open(IT_FILE, encoding="utf-8")).items():
        if last - 5 < int(y) <= last:
            for n, v in r["points"].items():
                out[n] = round(out.get(n, 0) + v, 3)
    return out


def year_start():
    """{страна: рейтинг сразу после прошлого обновления}. 23.12.2026 (пользователь): летом 2010
    Португалия 13→15 и Украина 11→13 — в мае +1 дала игра за победу в еврокубке, в июле ещё +1 мод. Нет записи — первый снимок после обновления."""
    try:
        years = json.load(open(LOG, encoding="utf-8"))["years"]
        last = max(years.values(), key=lambda r: r["date"])
        if last.get("after"):
            return last["after"]
        snaps = json.load(open(DATA / "world_ratings.json", encoding="utf-8"))["snaps"]
        s = next((s for s in snaps if s["date"] >= last["date"]), None)
        return {n: r[0] for n, r in s["rows"].items() if r[0]} if s else {}
    except Exception:
        return {}


def one_step(rating, step, start):
    """Шаг, при котором рейтинг за год (вместе с ростом от самой игры) уходит от start не больше чем на 1."""
    if not start:
        return step
    return max(start - STEP, min(start + STEP, rating + step)) - rating


def plan():
    ns = nations()
    c = curve(ns)
    rows, start = [], year_start()
    try:
        extra = intertoto_sum()
    except Exception:
        extra = {}
    for n, v in ns.items():
        v = {**v, "total": round(v["total"] + extra.get(n, 0), 3)}
        want = deserved(n, v, c)
        step = STEP if want >= v["rating"] + 0.75 else -STEP if want <= v["rating"] - 0.75 else 0
        step = one_step(v["rating"], step, start.get(n))
        rows.append({"nation": n, "rating": v["rating"], "total": v["total"], "deserved": round(want, 2), "step": step, "ptr": v["ptr"], "coef": v["coef"]})
    return sorted(rows, key=lambda r: -r["total"]), c


COMP_RATING = 0x6C                               # COMP+0x6C — рейтинг турнира (1..20): BLR_HIGHEST 9, BLR_CUP 8 на старте (MEMORY_MAP)
CUPS = ()                                         # 23.12.2026: кубок ведёт cups_follow (в обе стороны)          # 22.12.2026: Первая лига — в leagues_follow (−5 к Высшей)      # кубок и Первая лига идут за Высшей с отставанием 2011 года
TOP = (("Belarus", "BLR_HIGHEST", -3),)           # 19.12.2026: Высшая лига идёт за рейтингом страны (2012: страна 7, Высшая 10). Игра сама
                                                  # рейтинг турнира не меняет (пишет только NATION+0xE7) — без этого он стоял бы навсегда


def need_points(name="Belarus"):
    """Сколько очков за 5 сезонов нужно, чтобы мод поднял рейтинг страны на 1 (заслуженный ≥ рейтинг + 0,75). → (нужно, есть, рейтинг)"""
    rows, c = plan()
    r = next(x for x in rows if x["nation"] == name)
    x = (r["rating"] + 0.75 - (0 if FAIR else c["offset"].get(name, 0)) - c["a"]) / c["b"]
    return round(max(0.0, x) ** (1 / c["p"]), 2), r["total"], r["rating"]


GAPS = DATA / "league_gaps.json"
BLR_DB = {"Belarusian Second League": 3, "Belarusian Lower League": 1}     # Беларусь: стартовые рейтинги нижних лиг при Высшей 9 (MEMORY_MAP)
BLR_TOP_GAP = 0                                   # Беларусь: в честной карьере как все
FAIR = True                                       # 23.12.2026 новая карьера: никаких особых правил для Беларуси, без поправок стран
TOP_GAP = 0                                       # высшая лига = рейтинг страны у всех стран; нижние — со своим отставанием от высшей из базы


def _leagues():
    """{страна: {"ptr", "rating", "comps": {имя: ptr}}} — все лиги, где играют клубы страны (первая команда клуба)."""
    import diagnose as D
    import fmlayout as LY
    import world_ratings as W
    out = {}
    for c in M.club_table():
        try:
            nat = M.u32(c + LY.CLUB["nation"])
            ts = D.club_teams(c)
            cp = M.u32(ts[0] + LY.TEAM["comp"]) if ts else 0
            if not nat or not cp:
                continue
            if nat not in out:
                out[nat] = {"name": M.fm_string(nat + 0x20), "rating": M.mem(nat + RATING, 1)[0], "comps": {}}
            nm = W._name(cp, 0x24) or f"#{cp:x}"
            out[nat]["comps"].setdefault(nm, cp)
        except Exception:
            continue
    # 23.12.2026: «A Premier Division», «A Lower Division» — общие лиги-заглушки игры у многих стран (Ангола, Армения, Азербайджан…):
    # каждая страна тянула их рейтинг к себе, 90 перезаписей каждую неделю. Лига, где играют клубы нескольких стран, — не трогаем
    seen = {}
    for v in out.values():
        for cp in v["comps"].values():
            seen[cp] = seen.get(cp, 0) + 1
    for v in out.values():
        v["comps"] = {n: cp for n, cp in v["comps"].items() if seen[cp] == 1}
    return {v["name"]: v | {"ptr": k} for k, v in out.items() if v["name"]}


def _gaps(ls):
    """22.12.2026 (пользователь).
    Запоминаем один раз: высшая лига = страна + разрыв (стартовый из базы, но не ниже 0), каждая нижняя = высшая − её отставание
    в базе. Старт страны — до первого шага мода M1 (data/league_rating.json)."""
    if GAPS.exists():
        return json.load(open(GAPS, encoding="utf-8"))
    import re
    start = {}
    for y in sorted((json.load(open(LOG, encoding="utf-8")) if LOG.exists() else {"years": {}})["years"].items()):      # новая карьера: журнала M1 ещё нет
        for ch in y[1]["changes"]:
            m = re.match(r"(.+) (\d+)→(\d+)$", ch)
            if m and m.group(1) not in start:
                start[m.group(1)] = int(m.group(2))
    g = {}
    for nm, v in ls.items():
        db = {c: M.mem(p + COMP_RATING, 1)[0] for c, p in v["comps"].items()}
        if nm == "Belarus" and not FAIR:              # 23.12.2026: новая карьера — Беларусь как все (отставания нижних — из базы)
            top, top_db = "Belarusian Highest League", 9
            db.update(BLR_DB)
            db["Belarusian First League"] = top_db - 5        # Первая — минус 5 к Высшей (правило 2011 года)
            gap = BLR_TOP_GAP
        else:
            if not db:                                # 23.12.2026: у страны только общие лиги-заглушки — нечего вести
                continue
            top = max(db, key=db.get)
            top_db = db[top]
            gap = TOP_GAP if TOP_GAP is not None else max(0, top_db - start.get(nm, v["rating"]))
        # 23.12.2026 (пользователь): отставание вычитанием (Высшая 9 → 5, Первая
        # 5 − 4 = 1, Вторая 3 − 6 → 1) сплющивало нижние лиги в 1. Теперь доля от высшей, как в базе: Первая 5/9, Вторая 3/9, Низшая 1/9
        g[nm] = {"top": top, "gap": gap, "below": {c: r - top_db for c, r in db.items() if c != top},
                 "ratio": {c: round(r / top_db, 4) for c, r in db.items() if c != top and top_db}}
    __import__("safe_json").dump(g, GAPS)
    return g


def comp_table():
    """Все турниры мира из DATABASE_TABLE<COMP>: [(страна, имя, ptr)]. Страна — COMP+0x54."""
    import world_ratings as W
    out = []
    for t in M.fixed("?$DATABASE_TABLE@VCOMP@@")[0]:
        arr = M.u32(t + 4)
        if "COMP" not in (M.rtti(arr) or ""):
            continue
        data, n = M.u32(arr + 4), M.u32(arr + 8)
        for c in struct.unpack(f"<{n}I", M.mem(data, n * 4)):
            if not c or "RESERVE" in (M.rtti(c) or ""):
                continue
            nat = M.u32(c + 0x54)
            out.append((M.fm_string(nat + 0x20) if nat else "", W._name(c, 0x24) or "", c))
        break
    return out


def cups_follow(write=True, ls=None):
    """23.12.2026 (пользователь): кубки, суперкубки и прочие
    турниры страны (не лиги) идут за её высшей лигой в пропорции базы — доля «cups» в league_gaps.json, в обе стороны. → [изменения]"""
    g = json.load(open(GAPS, encoding="utf-8")) if GAPS.exists() else {}
    ls = ls or _leagues()
    out = []
    for nm, c, cp in comp_table():
        r = (g.get(nm) or {}).get("cups") or {}
        if c not in r or nm not in ls or (g[nm]["top"] not in ls[nm]["comps"]):
            continue
        top = M.mem(ls[nm]["comps"][g[nm]["top"]] + COMP_RATING, 1)[0]
        now = M.mem(cp + COMP_RATING, 1)[0]
        # 02.07.2011: Кубок Фарер в базе вдвое выше лиги (8 при 4), и за два года пропорция подняла его до 12 — выше Кубка Беларуси (7) и по два
        # уровня за год. Кубок, который и так выше своей лиги, стоит на месте базы, пока лига его не догонит
        want = max(1, min(20, round(top * r[c]) if r[c] <= 1 else max(top, (g[nm].get("cup_base") or {}).get(c, now))))
        if now != want:
            if write:
                M.write(cp + COMP_RATING, bytes([want]))
            out.append(f"{nm}: {c} {now}→{want}")
    return out


def leagues_follow(write=True):
    """Все лиги каждой страны идут за рейтингом страны (вверх и вниз): высшая = страна + разрыв, нижние = высшая − отставание. → [изменения]"""
    ls = _leagues()
    g = _gaps(ls)
    out = []
    for nm, v in ls.items():
        r = g.get(nm)
        if not r or r["top"] not in v["comps"]:
            continue
        top = max(1, min(20, v["rating"] + r["gap"]))
        for c, p in v["comps"].items():
            if c == r["top"]:
                want = top
            elif c in (r.get("ratio") or {}):
                want = max(1, min(20, round(top * r["ratio"][c])))
            elif c in r["below"]:
                want = max(1, min(20, top + r["below"][c]))
            else:
                want = None
            if want is None:
                continue
            now = M.mem(p + COMP_RATING, 1)[0]
            if now != want:
                if write:
                    M.write(p + COMP_RATING, bytes([want]))
                out.append(f"{nm}: {c} {now}→{want}")
    try:
        out += cups_follow(write, ls)
    except Exception:
        pass
    return out


def cup_follows():
    """18.12.2026 (пользователь).
    Рейтинг турнира читает игра: победа поднимает репутацию клуба к рейтингу · 500 и рейтинг лиги страны. На 28.03.2011
    Высшая 10, Кубок 9 — кубок не отстаёт. Правило: кубок не ниже «лига − отставание со старта»; вниз не трогаем. → [изменения]"""
    out = []
    out += leagues_follow()                           # 22.12.2026: все лиги всех стран за страной (вместо TOP и Первой лиги)
    for nation, league, gap in ():                    # TOP — прежнее правило только для Высшей Беларуси
        n = next((v for k, v in nations().items() if k == nation), None)
        lo = M.fixed(league)[0]
        if n and lo:
            lr, want = M.mem(lo[0] + COMP_RATING, 1)[0], max(1, min(20, n["rating"] - gap))
            if lr < want:
                M.write(lo[0] + COMP_RATING, bytes([want]))
                out.append(f"{league} {lr}→{want} (страна {n['rating']})")
    for league, cup, gap in CUPS:
        lo, co = M.fixed(league)[0], M.fixed(cup)[0]
        if not lo or not co:
            continue
        lr, cr = M.mem(lo[0] + COMP_RATING, 1)[0], M.mem(co[0] + COMP_RATING, 1)[0]
        want = max(1, min(20, lr - gap))
        if cr < want:
            M.write(co[0] + COMP_RATING, bytes([want]))
            out.append(f"{cup} {cr}→{want} (лига {lr})")
    return out


def apply():
    """Один раз за сезон: после 1 июля, когда еврокубки закончены."""
    import export_state as E
    import fmapi
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    old = json.load(open(LOG, encoding="utf-8")) if LOG.exists() else {"years": {}}
    season = str(today.year if today.month >= 7 else today.year - 1)
    old["years"] = {y: r for y, r in old["years"].items() if r["date"] <= str(today)}       # откат на старый сейв
    if today.month in (7, 8) or season not in old["years"]:           # Интертото идёт в июне–июле; позже матчи постепенно выпадают из памяти
        try:
            intertoto()
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Очки Интертото для рейтинга лиг не посчитаны", "detail": repr(e)[:150]})
    rows, _ = plan()
    if not old["years"]:                              # первый запуск: только запомнить точку отсчёта
        old["years"][season] = {"date": str(today), "changes": [], "note": "точка отсчёта"}
    elif season not in old["years"]:
        ch = []
        for r in rows:
            if r["step"]:
                M.write(r["ptr"] + RATING, bytes([max(1, min(20, r["rating"] + r["step"]))]))
                ch.append(f"{r['nation']} {r['rating']}→{r['rating'] + r['step']}")
        try:
            ch += cup_follows()
        except Exception as e:
            ch.append(f"кубок: {e!r}"[:80])
        try:                                          # 21.12.2026: лиги и кубки — в тот же день, а не с недельным снимком
            ch += leagues_follow()
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Рейтинги лиг за страной не сдвинуты", "detail": repr(e)[:150]})
        old["years"][season] = {"date": str(today), "changes": ch, "after": {r["nation"]: max(1, min(20, r["rating"] + r["step"])) for r in rows}}
        fmapi.log({"type": "system", "text": f"Мод M1: рейтинг лиг за сезон {season}", "detail": "; ".join(ch) or "без изменений"})
    __import__("safe_json").dump(old, LOG)
    try:                                              # 24.12.2026 (пользователь): рейтинг 16+ — богатая страна, правило для всех стран
        __import__("economy").apply()
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Экономика стран не проверена", "detail": repr(e)[:150]})
    return old["years"].get(season)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["apply"]:
        print(apply())
    else:
        rows, c = plan()
        print(f"зависимость: рейтинг = {c['a']} + {c['b']}·сумма^{c['p']}, стран {c['countries']}, средняя ошибка {c['mean_error']}")
        for i, r in enumerate(rows, 1):
            if i <= 12 or r["step"] or r["nation"] in ("Belarus", "Lithuania", "Ukraine", "Russia", "Poland", "Andorra"):
                print(f"{i:3} {r['nation']:22} рейтинг {r['rating']:2} заслужен {r['deserved']:5} шаг {r['step']:+d}  сумма {r['total']:6}  {r['coef']}")
        if "Belarus" in c["offset"]:
            f = lambda want: max(0, (want - c["offset"]["Belarus"] - c["a"]) / c["b"]) ** (1 / c["p"])
            print("Беларуси для рейтинга 8 / 10 / 14 / 20 нужно очков за 5 сезонов:", [round(f(w), 1) for w in (8, 10, 14, 20)])
