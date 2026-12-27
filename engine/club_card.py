"""Карточка «Клуб» для пульта (пользователь 16.12).
  python club_card.py → data/club.json; только чтение памяти

STADIUM_EXPANSION ([0x1629230+0x18] → массив): +0x08 мест добавится, +0x14 день года (с нуля), +0x16 год, +0x18 CLUB."""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import board_requests as B  # noqa: E402
import export_state as E    # noqa: E402
import fmmem as M           # noqa: E402

OUT = HERE.parent / "data" / "club.json"
USD = 1.9


def stadium_work(club):
    lst = M.u32(B.WORKS + 0x18)
    for i in range(min(M.u32(lst + 8), 2000)):
        b = M.mem(M.u32(M.u32(lst + 4) + 4 * i), 0x1C)
        if struct.unpack_from("<I", b, 0x18)[0] == club:
            day, year = struct.unpack_from("<2H", b, 0x14)
            # 19.12.2026 (пользователь): STADIUM_EXPANSION — сколько мест добавят, лежит в +4 (2 500), +8 = 0.
            # На время стройки игра закрывает часть трибун: 9 000 → 7 950
            add = struct.unpack_from("<i", b, 4)[0] or struct.unpack_from("<i", b, 8)[0]
            return {"seats": add, "ready": (datetime.date(year, 1, 1) + datetime.timedelta(days=day)).isoformat()}
    return None


def wages(club):
    """Зарплаты игроков против бюджета совета (пользователь 16.12). Контракты — из файла, который прогон
    обновляет каждый день; бюджет — CLUB_FINANCE +0xA8 (+0xDC — прибавка), £ в неделю · 7,6 = $ в месяц; +0x30 — деньги на покупки."""
    data = OUT.parent
    load = lambda f, d: json.load(open(data / f, encoding="utf-8")) if (data / f).exists() else d
    fin = M.u32(club + 0x118)
    g = lambda o: struct.unpack("<i", M.mem(fin + o, 4))[0]
    c = load("contracts_screen.json", {"date": None, "players": {}})
    spare = set(load("spare_since.json", {}))
    kind = {"Fu": "полный", "Pa": "частичный", "Yo": "юношеский"}
    rows = [{"name": n, "wage": round(__import__("transfer_list").our_share(n, v)), "end": v.get("end"), "open": bool(v.get("open_end")), "kind": kind.get((v.get("kind") or "")[:2], "аренда"), "spare": n in spare}
            for n, v in c["players"].items() if v.get("kind")]
    rows.sort(key=lambda r: -r["wage"])
    lim = [(v["date"], (v.get("result") or v.get("contract") or {}).get("limit")) for f in ("contracts_sent.json", "transfers_sent.json")
           for v in load(f, {}).values() if v.get("date")]
    lim = [x for x in lim if x[1]]
    # 19.12.2026 (пользователь): брали предел последнего контракта — им был юноша Ломако (роль с пределом
    # $1 100). Совет даёт предел по роли; показываем ключевую роль — наибольший предел за последние 90 дней
    if lim:
        top = max(x[0] for x in lim)
        since = (datetime.date.fromisoformat(top[:10]) - datetime.timedelta(days=90)).isoformat()
        lim = [max((x for x in lim if x[0] >= since), key=lambda x: x[1])]
    last = max(lim)[0] if lim else None
    now, cap = sum(r["wage"] for r in rows), round((g(0xA8) + g(0xDC)) * 7.6)
    return {"date": c["date"], "now": now, "cap": cap, "room": cap - now, "first": sum(r["wage"] for r in rows if not r["spare"]),
            "spare": sum(r["wage"] for r in rows if r["spare"]), "spare_n": sum(r["spare"] for r in rows),
            "one": max((x[1] for x in lim if x[0] == last), default=None), "one_date": last, "transfer": round(g(0x30) * USD), "players": rows}


def trade():
    """Купля-продажа за карьеру, $ (пользователь 23.12.2026) → {spent, earned, bought, sold, squad} или None"""
    try:
        c = json.load(open(HERE.parent / "data" / "manager_card.json", encoding="utf-8"))
        g = json.load(open(HERE.parent / "data" / "growth.json", encoding="utf-8"))
        n = lambda v: int(str(v).replace("$", "").replace(",", ""))
        return {"spent": n(c["spent"]), "earned": n(c["earned"]), "bought": c["stats"]["bought"], "sold": c["stats"]["sold"], "squad": g[max(g)].get("squad_value")}
    except (OSError, ValueError, KeyError):
        return None


def ratings():
    """19.12.2026 (пользователь):
    рейтинги турниров COMP+0x6C (1..20; от них репутация победителя) и место страны в таблице коэффициентов УЕФА."""
    out = {"comps": []}
    for cls, title in (("BLR_HIGHEST", "Высшая лига"), ("BLR_FIRST", "Первая лига"), ("BLR_CUP", "Кубок Беларуси")):
        try:
            o = M.fixed(cls)[0]
            if o:
                out["comps"].append({"name": title, "rating": M.mem(o[0] + 0x6C, 1)[0], "cls": cls})
        except Exception:
            pass
    try:
        import league_rating as LR
        n = LR.nations()
        rank = sorted(n.items(), key=lambda kv: -kv[1]["total"])
        b = n.get("Belarus")
        if b:
            out["uefa"] = {"place": 1 + [k for k, _ in rank].index("Belarus"), "of": len(rank), "points": b["total"],
                           "season": round(b["coef"][-1], 2) if b["coef"] else 0, "two_cl_from": round(rank[14][1]["total"], 1) if len(rank) > 14 else None}
            # 24.12.2026: сколько не хватает до 15-го места (два места в ЛЧ) после закрытия сезона, если остальные больше ничего не наберут
            try:
                live = json.load(open(Path(__file__).resolve().parent.parent / "data" / "uefa_live.json", encoding="utf-8"))["countries"]
                us, row = live["Belarus"], sorted(live.items(), key=lambda kv: -kv[1]["after"])
                out["uefa"]["season"] = us["season"]        # coef[-1] до закрытия сезона — ноль
                out["uefa"]["after"] = {"place": 1 + [k for k, _ in row].index("Belarus"), "points": us["after"], "club": row[14][0],
                                        "gap": round(row[14][1]["after"] - us["after"], 2), "win": round(2 / us["clubs"], 2)}
            except (OSError, ValueError, KeyError, IndexError, ZeroDivisionError):
                pass
            # 19.12.2026 (пользователь)
            i = [k for k, _ in rank].index("Belarus")
            above = rank[i - 1] if i else None
            need, have, rt = LR.need_points()
            last = [round(x, 2) for x in b["coef"][:-1]][-5:]
            out["uefa"]["next"] = {"name": above[0], "points": round(above[1]["total"], 2)} if above else None
            out["country_need"] = {"rating": rt, "need": need, "have": round(have, 2), "drop": last[0] if last else 0,
                                   "season_need": round(max(0.0, need - (have - (last[0] if last else 0))), 2)}
    except Exception:
        pass
    return out


SEASON_ROWS = (                                      # (ключ growth.json, название, лучше — больше (+1) / меньше (−1))
    ("country_place", "Место в стране (Высшая + Первая)", -1), ("division", "Лига", 1), ("place", "Место в своей лиге", -1), ("points_game", "Очков за матч", 1), ("euro", "Еврокубки: матчей / побед", 1),
    ("power", "Сила 11 лучших (уровень, в среднем)", 1), ("top_pa", "Потенциал 11 лучших (в среднем)", 1),
    ("young_core", "Молодых (до 21), кто дорастёт до уровня основы", 1), ("young_best", "Лучший потолок среди молодых", 1), ("rep", "Репутация клуба", 1), ("balance", "Деньги на счету, $", 1),
    ("squad_value", "Стоимость состава (оценка игры), $", 1), ("club_value", "Стоимость клуба: деньги + состав, $", 1),
    ("base", "Основная база, из 20", 1), ("youth", "Молодёжная база, из 20", 1), ("seats", "Мест на стадионе", 1), ("sponsor", "Спонсор за договор, $", 1),
    ("league", "Рейтинг лиги Беларуси, из 20", 1), ("league_rep", "Репутация клубов лиги (в среднем)", 1),
    ("league_power", "Сила Высшей лиги по игрокам (уровень 11 лучших клуба, в среднем)", 1), ("league_rivals", "Сила Высшей лиги без Барановичей", 1),
    ("league_world", "Место Высшей лиги в мире по силе игроков", -1))


def _compare(c, row, snaps, past):
    """Прошлый сезон: место и среднее в своей лиге (снимок лиги того года), место в мире (точное, если записано в growth.json, иначе оценка).
    → {показатель: {"league", "avg", "world", "about"}}"""
    out = {k: dict(v) for k, v in (row.get("ranks") or {}).items()}
    s = next((s for s in reversed(snaps) if c["year"] == s["date"][:4]), None)
    if s:
        me = s["clubs"]["FC Baranovichi"]
        top = [x for x in s["clubs"].values() if x["div"] == me["div"]]
        for k in ("rep", "balance", "base", "youth", "seats", "sponsor"):
            m, vs = USD if k in ("balance", "sponsor") else 1, [x[k] for x in top if x.get(k) is not None]
            out.setdefault(k, {"league": 1 + sum(v > me[k] for v in vs), "avg": round(sum(vs) / len(vs) * m, 1 if k in ("base", "youth") else None)})
    if (past.get(c["year"]) or {}).get("place"):
        out.setdefault("power", {"league": past[c["year"]]["place"]})
    vals = {k: row.get(k) for k in ("rep", "balance", "base", "youth", "seats", "power", "squad_value", "club_value")}
    vals = {k: v for k, v in vals.items() if v is not None and not (out.get(k) or {}).get("world")}
    if vals:
        for k, n in _world_then(c["year"], c["date"], vals).items():
            out.setdefault(k, {}).update(world=n, about=True)
    return out


def _world_then(year, date, vals):
    """Оценка места в мире за прошлый сезон считается один раз → data/world_then.json."""
    path = HERE.parent / "data" / "world_then.json"
    try:
        book = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        book = {}
    if (book.get(year) or {}).get("date") != date or set(vals) - set(book[year]["places"]):
        book[year] = {"date": date, "places": __import__("league_power").places(vals)}
        __import__("safe_json").dump(book, path)
    return {k: v for k, v in book[year]["places"].items() if k in vals}


_NATION, _SEEN = {}, {}


def _euro(m):
    """Еврокубковый ли матч: турнир в записи (с 19.12.2026), а в старых записях — соперник не из Беларуси, июль–декабрь
    (товарищеские с иностранцами — в межсезонье)."""
    c = str(m.get("comp") or "")
    if c:
        return c.startswith("EUR")
    if not "07" <= str(m.get("date") or "")[5:7] <= "12":
        return False
    opp = m["away"] if m.get("us") == 0 else m["home"]
    if not _NATION:                                   # в записях матча короткие имена (CLUB+0x30 «BATE»), полное — +0x20
        for c in M.club_table():
            try:
                nat = M.fm_string(M.u32(c + 0xDC) + 0x20)
                for o in (0x30, 0x20):
                    _NATION.setdefault(M.fm_string(c + o) or "", nat)
            except Exception:
                pass
    return _NATION.get(opp) not in (None, "Belarus")


def seasons(n=None):
    """19.12.2026 (пользователь): итог каждого из n прошлых сезонов (последний снимок data/growth.json в году) и сейчас.
    → {"cols": [{"year", "date", "now"}], "rows": [{"what", "better", "vals": [...]}]}"""
    import glob
    g = json.load(open(HERE.parent / "data" / "growth.json", encoding="utf-8"))
    days = sorted(g)
    if not days:
        return None
    now = days[-1]
    years = sorted({d[:4] for d in days if d[:4] < now[:4]})[-n if n else 0:]       # 19.12.2026: все сезоны (пользователь)
    cols = [{"year": y, "date": max(d for d in days if d[:4] == y), "now": False} for y in years] + [{"year": now[:4], "date": now, "now": True}]
    euro = {}                                          # матчи еврокубков по годам из записей матчей
    for f in glob.glob(str(HERE.parent / "data" / "match_live" / "*.json")):
        if f not in _SEEN:                             # каждый файл разбираем один раз за прогон (карточка строится часто)
            try:
                m = json.load(open(f, encoding="utf-8"))
                sc, u = m["frames"][-1]["score"], m["us"]
                _SEEN[f] = (str(m.get("date") or Path(f).stem)[:4], sc[u] > sc[1 - u]) if _euro(m) else None
            except (OSError, ValueError, KeyError, IndexError):
                _SEEN[f] = None
        if _SEEN[f]:
            e = euro.setdefault(_SEEN[f][0], [0, 0])
            e[0] += 1
            e[1] += _SEEN[f][1]
    rows = []
    try:                                               # сезоны до 10.01.2012 — по записям матчей (league_power.history)
        past = json.load(open(HERE.parent / "data" / "league_power_hist.json", encoding="utf-8"))
    except (OSError, ValueError):
        past = {}
    top = g[now].get("league_best")
    # 24.12.2026 (пользователь): под показателем — три ряда. Лига прошлых лет — из снимков data/league_track.json, мир — оценка по сегодняшним клубам
    world = g[now]
    if not world.get("ranks"):
        world = {**world, **__import__("league_power").now()}
    ranks = world.get("ranks") or {}
    try:
        snaps = [s for s in json.load(open(HERE.parent / "data" / "league_track.json", encoding="utf-8")) if "FC Baranovichi" in s["clubs"]]
    except (OSError, ValueError, KeyError):
        snaps = []
    deals = [(s["date"], s["clubs"]["FC Baranovichi"]["sponsor"]) for s in snaps]
    comp = [ranks if c["now"] else _compare(c, g[c["date"]], snaps, past) for c in cols]
    for key, what, better in SEASON_ROWS:
        if key == "league_world" and top:
            what += f" (стран {g[now].get('league_world_of')}; первая — {top[0]}, {str(top[1]).replace('.', ',')})"
        # место «сейчас» до первого тура — с прошлого сезона (по алфавиту мы первые)
        def pick(c):
            r = world if c["now"] else g[c["date"]]
            if key == "sponsor" and r.get(key) is None:
                v = next((v for d, v in reversed(deals) if d <= c["date"]), None)
                return round(v * USD) if v is not None else None
            if key == "country_place":
                return country_place(c["date"], r)
            if key == "division":
                return {"HIGHEST": "Высшая", "FIRST": "Первая"}.get(division(c["date"], r), division(c["date"], r))
            if key in ("league_power", "league_rivals") and r.get(key) is None:
                return (past.get(c["year"]) or {}).get(key)
            return r.get(key) if not (key in ("place", "points_game") and r.get("points_game") is None) else None
        vals = [(f"{euro.get(c['year'], [0, 0])[0]} / {euro.get(c['year'], [0, 0])[1]}" if key == "euro" else pick(c)) for c in cols]
        rows.append({"what": what, "better": better, "key": key, "vals": vals})
        if any(key in x for x in comp):
            part = lambda k: [(x.get(key) or {}).get(k) for x in comp]
            rows.append({"what": "место в лиге", "better": -1, "key": key + "_league", "vals": part("league"), "sub": True})
            if key != "sponsor":                          # договоры со спонсорами игра хранит только у белорусских клубов
                rows.append({"what": "место в мире", "better": -1, "key": key + "_world", "vals": part("world"), "sub": True,
                             "about": [bool((x.get(key) or {}).get("about")) for x in comp]})
            if key != "power":                            # средняя сила лиги — свой ряд ниже
                rows.append({"what": "в среднем в лиге", "better": 0, "key": key + "_avg", "vals": part("avg"), "sub": True})
    return {"cols": cols, "rows": rows, "world_of": world.get("world_of"), "league_of": world.get("highest_size")}


HIGHEST_SIZE = 14    # клубов в Высшей лиге Беларуси (2008–2012)


def division(d, r):
    """Лига снимка: записана (с 19.12.2026) или по истории карьеры — 2006–2007 Первая лига (соперники без БАТЭ и Динамо), с 2008 Высшая."""
    return r.get("division") or ("FIRST" if d < "2008-01-01" else "HIGHEST")


def country_place(d, r):
    """Место среди всех клубов страны: в Первой лиге над нами ещё вся Высшая (пользователь 19.12.2026)."""
    if not r.get("place") or r.get("points_game") is None:
        return None
    return r["place"] + (0 if division(d, r) == "HIGHEST" else r.get("highest_size") or HIGHEST_SIZE)


def history():
    """19.12.2026 (пользователь): графики на пульте (место, баланс, голы за матч)
    заполнял только демо-режим — прогон data/history.json не писал. Ряды из data/growth.json и data/matches.jsonl, последние 3 года."""
    g = json.load(open(HERE.parent / "data" / "growth.json", encoding="utf-8"))
    days = sorted(g)
    if not days:
        return {}
    since = f"{int(days[-1][:4]) - 3}-01-01"
    weeks, months = {}, {}
    for d in days:
        if d < since:
            continue
        r = g[d]
        # 19.12.2026 (пользователь): до первого тура у всех 0 очков, и мы по алфавиту — такие снимки (очков за матч нет) пропускаем,
        # на графике остаётся место с прошлого сезона
        cp = country_place(d, r)
        if cp:
            weeks[datetime.date.fromisoformat(d).strftime("%G-%V")] = (d, cp)
        if r.get("balance") is not None:
            months[d[:7]] = r["balance"]
    q = {}
    for line in open(HERE.parent / "data" / "matches.jsonl", encoding="utf-8"):
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if m.get("date", "") < since or not m.get("board") or m["date"][5:7] in ("01", "02", "03"):      # январь–март — товарищеские
            continue
        b = m["board"]
        us = 2 if b[0] == "Baranovichi" else 3
        k = f"{m['date'][:4]} Q{(int(m['date'][5:7]) - 1) // 3 + 1}"
        x = q.setdefault(k, [0, 0])
        x[0] += b[us]
        x[1] += 1
    out = {"position": [{"x": d, "y": v} for d, v in sorted(weeks.values())],
           "position_max": max([v for _, v in weeks.values()] + [14]) + 1,
           "balance_k": [{"x": k, "y": round(v / 1000)} for k, v in sorted(months.items())],
           "goals_per_game": [{"x": k, "y": round(a / n, 2)} for k, (a, n) in sorted(q.items()) if n]}
    __import__("safe_json").dump(out, HERE.parent / "data" / "history.json")
    return out


def build(name="FC Baranovichi"):
    import league_track as LT
    M.attach()
    s = B.status(name)
    club = E.find_club(name)
    snap = LT.snapshot()
    top = [c for c in snap["clubs"].values() if c["div"] == snap["clubs"][name]["div"]]      # наша лига
    me = snap["clubs"][name]
    DIVS = {10: "Высшая лига", 5: "Первая лига", 3: "Вторая лига"}
    usd = lambda v: round(v * USD)
    # 20.06.2007 (пользователь) — даты просьб, ответов, начала и конца работ
    book = json.load(open(B.ASKED, encoding="utf-8")) if B.ASKED.exists() else []
    _, last, wait = B.last_request(club)
    for f in s["facilities"]:
        mine = [x for x in book if f["name"].startswith(x["what"])]
        f["asked"] = mine[-1] if mine else None
        f["next"] = wait or s["date"]
    try:
        import honest as H
        if H.on():
            main, youth, rep = H.levels()
            paid = json.load(open(OUT.parent / "develop.json", encoding="utf-8")).get("done", [])
            st = next((x["date"] for x in reversed(paid) if x["what"] == "стадион"), None)
            for f in s["facilities"]:
                f["why"] = H.reason(main, youth, rep, f["level"], s["balance_gbp"] * USD, int(s["date"][5:7]), ".".join(reversed(st.split("-"))) if st and st[:4] >= str(int(s["date"][:4]) - 1) else None)
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Причина по базам не посчитана", "detail": repr(e)[:150]})
    try:
        done = json.load(open(OUT.parent / "develop.json", encoding="utf-8")).get("done", [])
    except (OSError, ValueError):
        done = []
    begun = next((x["date"] for x in reversed(done) if x["what"] == "стадион"), None)
    try:
        mp = json.load(open(OUT.parent / "money_plan.json", encoding="utf-8"))
    except (OSError, ValueError):
        mp = {}
    try:                                                  # 30.09.2007 (пользователь)
        import stadium_extras
        x = stadium_extras.state()
        extras = {"roof": x["roof"], "heating": x["heating"], "reputation": x["reputation"], "roof_usd": usd(x["roof_gbp"]), "heating_usd": usd(x["heating_gbp"]),
                  "need": {"cash": round(usd(x["need"]["cash"]), -4), "reputation": x["need"]["reputation"], "seats": x["need"]["seats"], "roof_reputation": 8000}}
    except Exception:
        extras = None
    try:
        import money_plan
        year = money_plan.year(mp) if mp else None
    except Exception:
        year = None
    waiting = []                                          # 18.12.2026, пользователь
    try:
        import develop as D
        _, opts, goal, _ = D.decide(name)
        for o in opts:
            waiting.append({"what": {"стадион": "Расширение стадиона", "основная": "Основная база", "молодёжная": "Молодёжная база"}.get(o["what"], o["what"]),
                            "state": "просим сейчас" if o.get("ok") else "ждёт", "cost_usd": usd(o["cost"]) if o.get("cost") else None,
                            "why": __import__("re").sub(r"£([\d,]+)", lambda m: f"${usd(int(m[1].replace(',', ''))):,}", o.get("why") or "")})
            if not o.get("ok") and "ноябр" in (o.get("why") or "") and int(s["date"][5:7]) not in (11, 12, 1):
                # 18.12.2026 (пользователь): в игре согласие совета = стройка сразу
                # (0x765DD0), отложить её нельзя — поэтому пишем, в какой день скрипт попросит сам
                waiting[-1]["why"] += f"; просим сами 1 ноября {s['date'][:4]} — раньше нельзя: согласие совета сразу начинает стройку"
    except Exception as e:
        waiting.append({"what": "Развитие клуба", "state": "не посчитано", "why": repr(e)[:120]})
    try:
        import search_window
        import datetime as _d
        today = _d.date.fromisoformat(s["date"])
        st, why = search_window.words(today)
        waiting.append({"what": "Трансферное окно", "state": st, "why": why})
    except Exception:
        pass
    waiting.append({"what": "Потолок зарплат", "state": "ждёт", "why": "совет пересчитывает его раз в год, 7–13 февраля; до этого новые контракты — только в свободное место"})
    out = {"date": s["date"], "waiting": waiting, "clubs": len(top), "league": DIVS.get(me["div"], "своя лига"), 
           "stadium": {**s["stadium"], "work": stadium_work(club), "begun": begun, "extras": extras}, "bases": s["facilities"],
           "money": {"balance": usd(s["balance_gbp"]), "month": {k: mp.get(k) for k in ("players_month", "staff_month", "other_month", "tv_month", "per_home_game", "drift_month")}, "low": mp.get("low_usd"), "year": year, "months": mp.get("months") or [], "wages": wages(club), "trade": trade()},
           "league_rating": snap["rating"], "ratings": ratings(), "seasons": seasons()}
    try:
        history()
    except Exception:
        pass
    __import__("safe_json").dump(out, OUT)
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(build(), ensure_ascii=False, indent=1))
