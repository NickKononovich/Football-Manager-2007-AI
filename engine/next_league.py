"""Насколько мы готовы к Высшей лиге (15.12.2026): сила лучшего 4-4-2 каждого её клуба и наша — в целом и по позициям.
  python next_league.py — только чтение памяти → data/next_league.json
Сила — diagnose.xi_strength (CA × знание позиции, шкала CA/10), та же, что в таблице Первой лиги на пульте."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "fmhook"), str(HERE.parent / "auto"), str(HERE)]
import diagnose as D         # noqa: E402
import export_state as ES    # noqa: E402
import fmlayout as L         # noqa: E402
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

DATA = HERE.parent / "data"


def top_clubs(home="FC Baranovichi"):
    """Клубы страны по дивизионам, без нас: {соревнование: [(клуб, основа)]}."""
    club = ES.find_club(home)
    nation = M.u32(club + L.CLUB["nation"])
    out = {}
    for c in M.club_table():
        if M.u32(c + L.CLUB["nation"]) != nation:
            continue
        ts = D.club_teams(c)
        comp = M.u32(ts[0] + L.TEAM["comp"]) if ts else 0
        if comp and c != club:
            out.setdefault(comp, []).append((c, ts[0]))
    return out


def strength(team, gd):
    import struct
    pl = []
    for ptr in M.team_players(team):
        try:
            p = ES.read_player(ptr, gd)
        except OSError:                       # у части игроков чужих клубов нет строки имени
            continue
        p["ca"] = struct.unpack("<h", M.mem(ptr + 0x14, 2))[0]
        pl.append(p)
    return D.xi_strength(pl)


def europe(stage_of=0):
    """Команды отбора Лиги чемпионов (EUR_CHAMPIONS_LEAGUE → стадии +0x90 → стадия +0x20/+0x24, MEMORY_MAP 18.12.2026):
    [(клуб, команда)] без нас. Это соперники, с которыми чемпиону Беларуси играть в июле."""
    import struct
    objs = M.fixed("EUR_CHAMPIONS_LEAGUE")[0]
    if not objs:
        return []
    o = objs[0]
    st = M.u32(M.u32(o + 0x90) + 4 * stage_of)
    p, n = M.u32(st + 0x20), M.u32(st + 0x24) & 0xFFFF
    home = ES.find_club("FC Baranovichi")
    out = []
    for t in (M.u32(p + 4 * k) for k in range(2 * n)):
        if M.try_mem(t, 4) and M.rtti(t) == ".?AVTEAM@@":
            c = M.u32(t + 0x38)
            if c != home:
                out.append((c, t))
    return out


def top_league(groups):
    """Сильнейшая лига страны: (соревнование, [(клуб, основа)])."""
    return max(groups.items(), key=lambda kv: sum(M.mem(c + 0xEB, 1)[0] for c, _ in kv[1]) if len(kv[1]) >= 8 else 0)


def rival_league(groups, gd):
    """С кем себя сравнивать: (соревнование, клубы, название в родительном падеже). 21.12.2026 (пользователь): раньше всегда бралась сильнейшая лига страны. Теперь — лига, где играем; на ступень выше
    смотрим, когда по силе мы в своей лиге в первой двойке или сезон сыгран и мы вышли (active)."""
    team = D.club_teams(ES.find_club("FC Baranovichi"))[0]
    mine, (top, teams) = M.u32(team + L.TEAM["comp"]), top_league(groups)
    if mine == top or len(groups.get(mine) or []) < 8:
        return top, teams, "Высшей лиги"
    here = sorted((strength(t, gd)[0] for _, t in groups[mine]), reverse=True)
    if strength(team, gd)[0] >= here[1] or active():
        return top, teams, "Высшей лиги"
    return mine, groups[mine], "Первой лиги" if "BLR_FIRST" in (M.rtti(mine) or "") else "нашей лиги"


def fresh(days=10):
    """Сравнение из data/next_league.json, а если оно старше days дней — новый расчёт."""
    import datetime
    p, gd = DATA / "next_league.json", ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
    r = json.load(open(p, encoding="utf-8")) if p.exists() else {}
    if "прошлый" in str(r.get("bench")):              # по прошлым данным живём недолго: 29.06.2011 участников ЛЧ уже объявили
        days = min(days, 2)
    # 24.11.2012: расчёт 30.11 жил бы до 9 декабря, а 12 игроков уходят 30.11 — рынок искал бы сильнее тех, кого уже нет (Ренатус, Кёртис, Очоа)
    try:
        import rating as R
        here = {p["name"] for p in R.squad(mode="fast", reserves=True)[1]}
        if here and any(x["who"] not in here for xs in (r.get("positions") or {}).values() for x in xs):
            days = 0
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Слабые места: свой состав не прочитан", "detail": repr(e)[:150]})
    if "league" not in r or "europe_xi" not in r or not 0 <= (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(r["date"])).days < days:
        r = run()
    return r


def run():
    gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
    groups = top_clubs()
    comp, teams, league = rival_league(groups, gd)
    # 18.12.2026 (пользователь): чемпион сильнее всей своей лиги,
    #  против неё нет — рынок пустел (market.json 0 с 17.01.2011), обмены не шли. Мы сильнейшие дома → равняемся на отбор ЛЧ
    bench, want_eu = "лига", False
    try:
        here = [strength(t, gd)[0] for _, t in teams]
        us0 = strength(D.club_teams(ES.find_club("FC Baranovichi"))[0], gd)[0]
        if here and comp == top_league(groups)[0] and us0 >= sorted(here)[-2] and M.u32(D.club_teams(ES.find_club("FC Baranovichi"))[0] + L.TEAM["comp"]) == comp:            # в первой двойке страны — уже уровень еврокубков
            want_eu = True
            eu = europe()
            if len(eu) >= 16:
                teams, bench = eu, "отбор Лиги чемпионов"
    except Exception:
        pass
    rows = []
    for c, t in teams:
        s, xi = strength(t, gd)
        rows.append({"club": M.fm_string(c + L.CLUB["name_short"]), "xi": s, "slots": [(r, n, v) for r, n, v in xi]})
    rows.sort(key=lambda r: -r["xi"])
    us, my = strength(D.club_teams(ES.find_club("FC Baranovichi"))[0], gd)
    pos = {}
    for k, role in enumerate(R.SLOTS_442):
        vals = sorted((r["slots"][k][2] for r in rows if r["slots"]), reverse=True)
        mid = vals[len(vals) // 2] if vals else 0
        pos.setdefault(role, []).append({"who": my[k][1], "us": my[k][2], "middle": mid, "best": vals[0] if vals else 0, "gap": round(mid - my[k][2], 1)})
    # 18.12.2026: летом новый розыгрыш ЛЧ ещё пуст (команды появятся на жеребьёвке) — берём уровень отбора из прошлого расчёта
    old = json.load(open(DATA / "next_league.json", encoding="utf-8")) if (DATA / "next_league.json").exists() else {}
    if bench == "лига" and want_eu and old.get("europe_positions"):
        pos, bench = {r: [{**x, "who": next((y["who"] for y in pos.get(r, []) if y["who"] == x["who"]), x["who"])} for x in v] for r, v in pos.items()}, "отбор Лиги чемпионов (прошлый расчёт)"
        for r, v in pos.items():
            ep = old["europe_positions"].get(r) or {}
            for x in v:
                if ep:
                    x["middle"], x["best"], x["gap"] = ep["middle"], ep["best"], round(ep["middle"] - x["us"], 1)
    eu_pos = old.get("europe_positions") or {}
    if bench.startswith("отбор Лиги чемпионов") and "прошлый" not in bench:
        eu_pos = {r: {"middle": v[0]["middle"], "best": v[0]["best"]} for r, v in pos.items()}
    # 27.06.2011: летом розыгрыш ЛЧ пуст — позиции брали из прошлого расчёта, а место считали среди клубов Беларуси: «1-е в отборе ЛЧ» (было 9-е),
    # и market.weak искал две позиции вместо всех восьми — ровно в трансферное окно. Место — тоже среди клубов ЛЧ прошлого расчёта
    eu_xi, rank = old.get("europe_xi") or [], 1 + sum(r["xi"] > us for r in rows)
    if bench.startswith("отбор Лиги чемпионов") and "прошлый" not in bench:
        eu_xi = [r["xi"] for r in rows]
    elif "прошлый" in bench:
        top = sum(x["best"] for v in pos.values() for x in v) / max(1, sum(len(v) for v in pos.values()))
        rank = 1 + sum(x > us for x in eu_xi) if eu_xi else 1 + (top > us)      # сил клубов нет — хотя бы «не первые», пока лучшие сильнее
    out = {"date": gd, "bench": bench, "league": "отбора Лиги чемпионов" if bench != "лига" else league, "europe_positions": eu_pos, "europe_xi": eu_xi, "us": us, "rank": rank, "clubs": [{"club": r["club"], "xi": r["xi"]} for r in rows], "positions": pos}
    __import__("safe_json").dump(out, DATA / "next_league.json")
    return out


def active():
    """Пора ли равняться на Высшую лигу: сезон сыгран и мы в двойке — или мы уже в ней."""
    t = json.load(open(DATA / "state.json", encoding="utf-8"))["table"]["rows"]
    if any(r["club"] in ("BATE", "Dinamo Minsk", "MTZ-Ripo") for r in t):
        return True
    me = next(r for r in t if r["club"] == "Baranovichi")
    return me["pos"] <= 2 and me["p"] >= 2 * (len(t) - 1)


WEAK_BY = 1.5             # настолько слабее середины Высшей лиги — позицию надо усилить (шкала CA/10)


def weak_slots(days=14):
    """{роль: (кто, его сила, почему)} — худшие три позиции против середины Высшей лиги; пусто, пока не вышли. Обновление раз в 14 дней."""
    if not active():
        return {}
    r = fresh(days)
    l = sorted(((x["gap"], role, x) for role, xs in r["positions"].items() for x in xs if x["gap"] >= WEAK_BY), key=lambda z: -z[0])[:3]
    return {role: (x["who"], x["us"], f"на {g} слабее середины {r['league']} ({x['middle']})") for g, role, x in l}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run()
    print(r["date"], "мы", r["us"], "— были бы", r["rank"], "из", len(r["clubs"]) + 1)
    for c in r["clubs"]:
        print(f"  {c['club']:24}{c['xi']}")
    for role, l in r["positions"].items():
        for x in l:
            print(f"{role:3} {x['who']:24} мы {x['us']:5} середина {x['middle']:5} лучший {x['best']:5} не хватает {x['gap']}")


def cl_status():
    """Где мы в Лиге чемпионов — из памяти (20.12.2026, для вех автопилота): стадии EUR_CHAMPIONS_LEAGUE +0x90 (0 — отбор CUP_STAGE,
    1 — группа GROUP_STAGE, 2+ — плей-офф CUP_STAGE), команды стадии +0x20 (2×число по +0x24). → (стадия, текст)."""
    objs = M.fixed("EUR_CHAMPIONS_LEAGUE")[0]
    if not objs:
        return None, "турнира нет в памяти"
    home = ES.find_club("FC Baranovichi")
    arr, best = M.u32(objs[0] + 0x90), None
    if not arr:                                       # 11.06.2013: после конца сезона ЛЧ стадии сняты (+0x90 = 0) до новой жеребьёвки
        return None, "стадии сняты — турнир нового сезона ещё не составлен"
    names = {0: "отбор", 1: "групповой этап", 2: "плей-офф"}
    total, enter = 0, ""
    for i in range(8):
        st = M.u32(arr + 4 * i)
        if not st or not M.try_mem(st, 0x28) or not (M.rtti(st) or "").endswith("STAGE@@"):     # 19.06.2013: за стадиями — чужие объекты
            break
        p, n = M.u32(st + 0x20), M.u32(st + 0x24) & 0xFFFF
        if not p or n > 200:
            continue
        for k, t in enumerate(M.u32(p + 4 * k) for k in range(2 * n)):
            if t and M.try_mem(t, 0x3C) and M.rtti(t) == ".?AVTEAM@@":
                total += 1
                if M.u32(t + 0x38) == home:
                    best = i
                    if i == 0 and n == 57:            # 18.07.2012: записи по 8 байт по порядку вступления: 22 с 1-го раунда, 17 со 2-го, 18 с 3-го (22/2 + 17 = 28, 28/2 + 18 = 32)
                        enter = "отбор, вступаем " + ("с 1-го раунда" if k // 2 < 22 else "со 2-го раунда (около 28.07)" if k // 2 < 39 else "с 3-го раунда (около 11.08)")
    if best is None:                                  # 19.06.2013: новый розыгрыш создан, команды впишет жеребьёвка — это не «нас нет»
        return None, "нас в турнире нет" if total else "новый розыгрыш создан, команд ещё нет (ждём жеребьёвку отбора)"
    return best, enter if best == 0 and enter else names.get(best, f"плей-офф, стадия {best}")
