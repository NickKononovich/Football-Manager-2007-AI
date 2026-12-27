"""Где мы в еврокубке — для первой страницы пульта: таблица группы или пары на вылет.

  python euro_table.py        → собрать, показать и записать в data/state.json

16.12.2010 (пользователь)."""
import datetime
import glob
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
DATA = HERE.parent / "data"
TITLE = {"EUR_CHAMPIONS_LEAGUE": "Лига чемпионов", "EUR_UEFA_CUP": "Кубок УЕФА", "EUR_INTERTOTO_CUP": "Интертото"}
US = "Baranovichi"


def _group():
    """(турнир, строки таблицы) группы, где мы играем, или None."""
    import export_state as E
    import fmmem as M
    L = E.L
    mine = M.u32(M.u32(E.find_club("FC Baranovichi") + L.CLUB["teams"] + 4))
    for s in M.steady("LEAGUE_STAGE")[0]:
        try:
            comp = (M.rtti(M.u32(s + L.LEAGUE_STAGE["comp"])) or "").replace(".?AV", "").rstrip("@")
            n, p = M.u32(s + L.LEAGUE_STAGE["count"]) & 0xFF, M.u32(s + L.LEAGUE_STAGE["rows"])
            if not comp.startswith("EUR_") or not 3 <= n <= 8:
                continue
            out = []
            for i in range(n):
                r = M.mem(p + i * L.TABLE_ROW_SIZE, L.TABLE_ROW_SIZE)
                t, x = struct.unpack_from("<I", r, 0)[0], E.read_block(r, L.TABLE_BLOCKS["total"])
                out.append({"club": M.fm_string(M.u32(t + L.TEAM["club"]) + L.CLUB["name_short"]), "me": t == mine, "p": x["p"], "w": x["w"], "d": x["d"], "l": x["l"],
                            "gf": x["gf"], "ga": x["ga"], "gd": x["gf"] - x["ga"], "pts": x["pts"]})
        except OSError:
            continue
        if any(x["me"] for x in out):
            out.sort(key=lambda x: (-x["pts"], -x["gd"], -x["gf"]))
            return comp, [x | {"pos": i} for i, x in enumerate(out, 1)]
    return None


def _played(today, comp="EUR_"):
    """Наши матчи этого розыгрыша (с июля) со счётом; comp — начало класса турнира."""
    import schedule
    y = int(today[:4]) - (today[5:7] < "06")
    boards, out = {**schedule._boards(str(y)), **schedule._boards(str(y + 1))}, []
    for f in sorted(glob.glob(str(DATA / "match_live" / "20??-??-??.json"))):
        day = Path(f).stem
        if not f"{y}-06-15" <= day <= today:
            continue
        try:
            d = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        b = boards.get(day)
        if not str(d.get("comp")).startswith(comp) or not b or US not in b[:2]:
            continue
        home = b[0] == US
        out.append({"date": day, "comp": d["comp"], "home": home, "opponent": b[1] if home else b[0], "gf": b[2] if home else b[3], "ga": b[3] if home else b[2]})
    return out


def build():
    import export_state as E
    import fixtures as FX
    import fmmem as M
    import stakes
    today = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    ahead = [{"date": x["date"], "comp": x["comp"], "home": x["home"], "opponent": x["opponent"]} for x in FX.fixtures()
             if str(x["comp"]).startswith("EUR_") and x["date"] >= today and not x.get("score")]
    done, g = _played(today), _group()
    if not ahead and not done:
        return None
    comp = ahead[0]["comp"] if ahead else g[0] if g else done[-1]["comp"]
    out = {"comp": comp, "title": TITLE.get(comp, comp), "rows": [], "note": "", "matches": []}
    clubs = {x["club"] for x in g[1]} if g else set()
    first = min((x["date"] for x in done if x["opponent"] in clubs), default=None)      # первый матч группы; раньше него — отбор
    ko = [x for x in done + ahead if x["opponent"] not in clubs and (not g or first and x["date"] > first)]
    if g and not ko:
        rows, need = g[1], max(stakes.GROUP_PLACES.get(g[0]) or [2])
        me = next(x for x in rows if x["me"])
        out |= {"stage": "group", "rows": rows, "places": need, "matches": [x for x in done + ahead if x["opponent"] in clubs]}
        over = all(x["p"] >= len(rows) - 1 for x in rows) if len(rows) == 5 else not ahead and me["p"] >= 2 * (len(rows) - 1)
        out["note"] = (f"группа окончена, {me['pos']}-е место: " + ("вышли в плей-офф, ждём жеребьёвку" if me["pos"] <= need else "выбыли")) if over \
            else f"дальше проходят {need} из {len(rows)}"
        return out
    if not ko:
        return None
    opp = ko[-1]["opponent"]
    legs = [x for x in ko if x["opponent"] == opp]
    seen = [x for x in legs if "gf" in x]
    f, a = sum(x["gf"] for x in seen), sum(x["ga"] for x in seen)
    out |= {"stage": "ko" if g else "qual", "matches": legs}
    head = "плей-офф" if g else "отбор"
    if not seen:
        out["note"] = f"{head}: соперник {opp}"
    elif any("gf" not in x for x in legs):
        out["note"] = f"{head}: против {opp} по сумме {f}:{a}, впереди ответный матч"
    else:
        aw = (sum(x["gf"] for x in seen if not x["home"]), sum(x["ga"] for x in seen if x["home"]))
        res = "прошли дальше, ждём жеребьёвку" if (f, aw[0]) > (a, aw[1]) else "выбыли" if (f, aw[0]) < (a, aw[1]) else "решили пенальти"
        out["note"] = f"{head}: против {opp} по сумме {f}:{a} — {res}"
    return out


PAIRS = DATA / "cup_pairs.json"          # игра стирает сыгранные пары — помним сами: {турнир: {"дата|хозяева|гости": [голы, голы] или null}}
ROUNDS = {1: "Финал", 2: "1/2", 4: "1/4", 8: "1/8", 16: "1/16", 32: "1/32"}


# 22.06.2011 (пользователь): размер раунда считали по числу известных пар, и три пары предварительного
# раунда стали, а 16 пар июля — «полуфиналом». Устройство кубка одинаковое каждый год (RESULT, розыгрыши 2009/10 и 2010/11):
# (название, пар, месяцы первого матча, сходится ли сетка к следующему раунду). Высшая лига вступает с 1/16
CALENDAR = {"BLR_CUP": (("Предварительный раунд", 3, (6,), False), ("Первый круг", 16, (7,), False), ("1/16", 16, (8,), True), ("1/8", 8, (9, 10), True),
                        ("1/4", 4, (3, 4), True), ("1/2", 2, (4, 5), True), ("Финал", 1, (5, 6), True))}
ENTER = {"BLR_CUP": "1/16"}


def _results(comp, since):
    """Сыгранные матчи турнира с даты since из RESULT (игра хранит их около полутора лет): {ключ: счёт}."""
    import fixtures as FX
    import fmmem as M
    out, kind = {}, {}
    for o in M.steady("RESULT", limit=300000)[0]:
        try:
            b = M.mem(o, 0x94)
            p = struct.unpack_from("<I", b, 8)[0]
            if p not in kind:
                kind[p] = (M.rtti(p) or "").replace(".?AV", "").rstrip("@")
            if kind[p] != comp:
                continue
            d, y = struct.unpack_from("<HH", b, 0x3C)
            day = (datetime.date(y, 1, 1) + datetime.timedelta(days=d)).isoformat()
            if day >= since:
                out[f"{day}|{FX.team_name(struct.unpack_from('<I', b, 0x1C)[0])}|{FX.team_name(struct.unpack_from('<I', b, 0x28)[0])}"] = [b[0x88], b[0x8E]]
        except (OSError, ValueError, struct.error):
            continue
    return out


def remember(comp, today, since="9999"):
    """Матчи кубка всех клубов из памяти игры → в PAIRS; с since — ещё и сыгранные, со счётом. → {ключ: счёт}"""
    import fixtures as FX
    import fmmem as M
    old = json.load(open(PAIRS, encoding="utf-8")) if PAIRS.exists() else {}
    mine = old.setdefault(comp, {})
    for o in M.steady("FIXTURE", limit=300000)[0]:
        if M.rtti(o) != ".?AVFIXTURE@@":
            continue
        b = M.mem(o, 0x44)
        if (M.rtti(struct.unpack_from("<I", b, 8)[0]) or "").replace(".?AV", "").rstrip("@") != comp:
            continue
        h, a = struct.unpack_from("<I", b, 0x1C)[0], struct.unpack_from("<I", b, 0x28)[0]
        d, y = struct.unpack_from("<HH", b, 0x3C)
        if not h or not a or not 2000 < y < 2100:
            continue
        day = (datetime.date(y, 1, 1) + datetime.timedelta(days=d)).isoformat()
        key, score = f"{day}|{FX.team_name(h)}|{FX.team_name(a)}", None if 0xFF in (b[0x20], b[0x2C]) else [b[0x20], b[0x2C]]
        if day > today:                                   # у несыгранного ответного матча в этих байтах счёт первого
            score = None
        if score or key not in mine:
            mine[key] = score
    mine.update(_results(comp, since))
    __import__("safe_json").dump(old, PAIRS)
    return mine


def bracket(comp, today, since):
    """Сетка на вылет с since: [{"name", "ties": [{a, b, me, legs, sum, win}]}] от первого известного раунда до финала; None — жеребьёвки ещё не было."""
    ties = {}
    for k, score in sorted(remember(comp, today, since).items()):
        day, h, a = k.split("|")
        if day < since:
            continue
        t = ties.setdefault(frozenset((h, a)), {"a": h, "b": a, "me": US in (h, a), "legs": []})
        t["legs"].append({"date": day, "home": h, "score": score})
    waves = []                                            # раунд — пары, чьи первые матчи в пределах недели
    for t in sorted(ties.values(), key=lambda t: t["legs"][0]["date"]):
        if waves and (datetime.date.fromisoformat(t["legs"][0]["date"]) - datetime.date.fromisoformat(waves[-1][0]["legs"][0]["date"])).days <= 7:
            waves[-1].append(t)
        else:
            waves.append([t])
    for i, w in enumerate(waves):
        after = {c for t in (waves[i + 1] if i + 1 < len(waves) else []) for c in (t["a"], t["b"])}
        for t in w:
            done = [x for x in t["legs"] if x["score"]]
            if done:
                t["sum"] = [sum(x["score"][x["home"] != c] for x in done) for c in (t["a"], t["b"])]
            t["win"] = next((c for c in (t["a"], t["b"]) if c in after), None)
            if not t["win"] and len(done) == len(t["legs"]) and t["sum"][0] != t["sum"][1]:
                t["win"] = t["a"] if t["sum"][0] > t["sum"][1] else t["b"]
    if waves:
        waves[-1].sort(key=lambda t: not t["me"])         # наша пара — сверху
    for i in range(len(waves) - 2, -1, -1):               # линии сходятся: победители стоят рядом с тем, с кем играют дальше
        place = {c: j for j, t in enumerate(waves[i + 1]) for c in (t["a"], t["b"])}
        waves[i].sort(key=lambda t: min(place.get(t["a"], 99), place.get(t["b"], 99)))
    if not waves:
        return None
    out = []
    if comp in CALENDAR:
        left = list(waves)
        for name, n, months, tree in CALENDAR[comp]:
            w = left.pop(0) if left and int(left[0][0]["legs"][0]["date"][5:7]) in months else []
            if w or out:                                  # до первого известного раунда пустых не рисуем
                out.append({"name": name, "ties": w + [None] * (n - len(w)), "flat": not tree})
        if not left:
            return out
        out = []                                          # раунд не по расписанию — считаем по числу пар, как раньше
    size = 1
    while size < len(waves[0]):
        size *= 2
    while size:
        w = waves.pop(0) if waves else []
        out.append({"name": ROUNDS.get(size, f"1/{size}"), "ties": w + [None] * (size - len(w))})
        size //= 2
    return out


def way(played):
    """Пройденные раунды по нашим матчам: пары, сыгранные до нынешней сетки (чужие пары тех раундов игра уже стёрла). → [{name, past, ties: [наша]}]"""
    out = []
    for x in played:
        if not out or out[-1]["opp"] != x["opponent"] or out[-1]["comp"] != x["comp"]:
            out.append({"opp": x["opponent"], "comp": x["comp"], "legs": []})
        out[-1]["legs"].append({"date": x["date"], "home": US if x["home"] else x["opponent"], "score": [x["gf"], x["ga"]] if x["home"] else [x["ga"], x["gf"]]})
    for i, w in enumerate(out):
        done = [sum(l["score"][l["home"] != c] for l in w["legs"]) for c in (US, w["opp"])]
        went = i + 1 < len(out) and out[i + 1]["comp"] == w["comp"]
        w["tie"] = {"a": US, "b": w["opp"], "me": True, "legs": w["legs"], "sum": done,
                    "win": US if went or done[0] > done[1] else w["opp"] if done[0] < done[1] else None}
    return out


def cup():
    """Кубок Беларуси: сетка и строка, где мы."""
    import export_state as E
    import fmmem as M
    today = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    y = int(today[:4]) - (today[5:7] < "06")
    b = bracket("BLR_CUP", today, f"{y}-06-15")
    if not b:
        return {"title": "Кубок Беларуси", "note": "пар ещё нет", "bracket": None}
    here = {x["date"] for r in b for t in r["ties"] if t for x in t["legs"]}
    if not b[0].get("flat"):                              # начало сетки игра уже стёрла — свои раунды из записей матчей
        past = way([x for x in _played(today, "BLR_CUP") if x["date"] not in here])
        size = 2 * len(b[0]["ties"])
        for w in reversed(past):                          # раунды идут подряд: перед четвертьфиналом был 1/8 и так далее
            w["tie"]["win"] = US
            b.insert(0, {"name": ROUNDS.get(size, f"1/{size}"), "past": True, "ties": [w["tie"]]})
            size *= 2
    rnd = next((r for r in reversed(b) if any(t for t in r["ties"])), b[0])
    me = next((t for t in rnd["ties"] if t and t["me"]), None)
    if rnd.get("flat") and not any(t and t["me"] for r in b for t in r["ties"]):
        return {"title": "Кубок Беларуси", "note": f"сейчас {rnd['name'].lower()}, мы вступаем с {ENTER['BLR_CUP']} в августе", "bracket": b, "wait": True}
    return {"title": "Кубок Беларуси", "note": _line(rnd["name"], me), "bracket": b}


def _line(name, t):
    if not t:
        return f"сейчас {name}, нас там нет"
    opp = t["b"] if t["a"] == US else t["a"]
    if t.get("win"):
        return f"{name}: " + ("прошли " if t["win"] == US else "уступили ") + opp
    nxt = next((x for x in t["legs"] if not x["score"]), None)
    return f"{name}: соперник {opp}" + (f", матч {nxt['date'][8:]}.{nxt['date'][5:7]} {'дома' if nxt['home'] == US else 'в гостях'}" if nxt else "")


def euro():
    """build() + сетка плей-офф: до жеребьёвки — пустая, с 1/16 (Кубок УЕФА) или 1/8 (ЛЧ)."""
    import export_state as E
    import fmmem as M
    d = build()
    if not d or d.get("stage") == "qual":
        return d
    today = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    y = int(today[:4]) - (today[5:7] < "06")
    d["bracket"] = bracket(d["comp"], today, f"{y + 1}-01-01")
    d["drawn"] = bool(d["bracket"])
    if not d["bracket"]:
        size, d["bracket"] = 16 if d["comp"] == "EUR_UEFA_CUP" else 8, []
        while size:
            d["bracket"].append({"name": ROUNDS[size], "ties": [None] * size})
            size //= 2
    g = _group()
    clubs = {x["club"] for x in g[1]} if g else set()
    here = {x["date"] for r in d["bracket"] for t in r["ties"] if t for x in t["legs"]}
    before = [w for w in way([x for x in _played(today) if x["opponent"] not in clubs and x["date"] not in here])]
    head, k = [], {}
    for w in before:
        k[w["comp"]] = k.get(w["comp"], 0) + 1
        head.append({"name": ("Отбор ЛЧ, " if "CHAMPIONS" in w["comp"] else "Интертото, " if "INTERTOTO" in w["comp"] else "Кубок УЕФА, ") + f"{k[w['comp']]}-й соперник",
                     "past": True, "ties": [w["tie"]]})
    if g and g[0] == d["comp"]:
        me = next(x for x in g[1] if x["me"])
        head.append({"name": "Группа", "past": True, "ties": [], "place": me["pos"], "pts": me["pts"]})
    d["bracket"] = head + d["bracket"]
    if not d["rows"]:
        g = _group()                                      # в плей-офф группу тоже показываем, пока игра её держит
        if g and g[0] == d["comp"]:
            import stakes
            clubs = {x["club"] for x in g[1]}
            d |= {"rows": g[1], "places": max(stakes.GROUP_PLACES.get(g[0]) or [2]), "matches": [x for x in _played(today) if x["opponent"] in clubs] + d["matches"]}
    return d


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import fmmem as M
    M.attach()
    e, c = euro(), cup()
    print(e and e["note"], [(r["name"], len(r["ties"])) for r in e["bracket"]] if e and e.get("bracket") else None)
    print(c["note"])
    for r in c["bracket"] or []:
        print(r["name"], [t and (t["a"], t["b"], t.get("sum"), t.get("win")) for t in r["ties"]])
    p = DATA / "state.json"
    s = json.load(open(p, encoding="utf-8"))
    s.update(euro=e, cup=c)
    __import__("safe_json").dump(s, p)
