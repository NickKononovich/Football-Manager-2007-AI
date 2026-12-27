"""Сила лиги по игрокам: средний уровень (CA) 11 лучших каждого клуба, среднее по клубам лиги. 10.01.2012, пользователь.
Только чтение памяти, ~2 с на все 10 тыс. клубов. Пишет growth.record → data/growth.json.
  python league_power.py          — сейчас: наша лига и высшие лиги мира
  python league_power.py history  — прошлые сезоны по записям матчей → data/league_power_hist.json"""
import collections
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M  # noqa: E402

DATA = HERE.parent / "data"
HIST = DATA / "league_power_hist.json"
MIN_CLUBS = 6          # в лиге меньше клубов с полными составами — игра её почти не наполняет, сравнивать нечестно


def scan(more=None):
    """→ {лига (ptr): [(страна ptr, команда ptr, уровень 11 лучших или None)]}"""
    import diagnose as D
    import fmlayout as L
    out = collections.defaultdict(list)
    for c in M.club_table():
        try:
            ts, nat = D.club_teams(c), M.u32(c + L.CLUB["nation"])
            cp = M.u32(ts[0] + L.TEAM["comp"]) if ts else 0
            if not cp or not nat:
                continue
            first = [M.mem(p + 0x14, 0x14) for p in M.team_players(ts[0])]
            ca = sorted((struct.unpack_from("<h", b)[0] for b in first), reverse=True)[:11]
            if more is not None:                          # клуб и стоимость всех его игроков (PERSON+0x24, £)
                rest = [M.mem(p + 0x14, 0x14) for t in ts[1:] for p in M.team_players(t)]
                more[ts[0]] = (c, sum(struct.unpack_from("<i", b, 0x10)[0] for b in first + rest))
            out[cp].append((nat, ts[0], sum(ca) / 11 if len(ca) == 11 else None))
        except Exception:
            continue
    return out


def tops(groups=None):
    """Высшая лига каждой страны (сильнейшая по игрокам среди её лиг). → [(сила, страна, лига ptr)] по убыванию"""
    best = {}
    for cp, v in (groups or scan()).items():
        full = [x[2] for x in v if x[2] is not None]
        nat, n = collections.Counter(x[0] for x in v).most_common(1)[0]
        if len(full) < MIN_CLUBS or n < 0.6 * len(v):         # общая лига-заглушка многих стран — не лига страны
            continue
        s = sum(full) / len(full)
        if nat not in best or s > best[nat][0]:
            best[nat] = (s, M.fm_string(nat + 0x20), cp)
    return sorted(best.values(), reverse=True)


def now():
    """→ {"league_power", "league_rivals" (без нас), "league_world" (место среди высших лиг), "league_world_of", "league_best": [страна, сила]}"""
    import diagnose as D
    import export_state as E
    import fmlayout as L
    us = D.club_teams(E.find_club("FC Baranovichi"))[0]
    more = {}
    ours, groups = M.u32(us + L.TEAM["comp"]), scan(more)
    mine = [(t, s) for _, t, s in groups[ours] if s is not None]
    rivals = [s for t, s in mine if t != us]
    top = tops(groups)
    out = {"league_power": round(sum(s for _, s in mine) / len(mine), 1), "league_rivals": round(sum(rivals) / len(rivals), 1),
           "league_best": [top[0][1], round(top[0][0], 1)], "league_world_of": len(top)}
    place = next((i + 1 for i, x in enumerate(top) if x[2] == ours), None)
    try:
        out.update(ranks(us, groups, ours, more))
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Место клуба в лиге и в мире не посчитано", "detail": repr(e)[:150]})
    return out | ({"league_world": place} if place else {})


_ROWS = {}             # {команда: показатели} последнего обхода мира — для places()


def places(vals):
    """Каким по счёту в мире был бы клуб с такими показателями СЕГОДНЯ: {показатель: значение ($)} → {показатель: место}. Прошлые сезоны мира игра
    не хранит, поэтому для них это оценка (пользователь 24.12.2026: ряды)."""
    if not _ROWS:
        now()
    return {k: 1 + sum(r.get(k) is not None and r[k] > v for r in _ROWS.values()) for k, v in vals.items() if v is not None}


def ranks(us, groups, ours, more):
    """24.12.2026 (пользователь): место нашего клуба среди клубов своей лиги и среди
    всех клубов мира. → {"ranks": {показатель: {"avg" — среднее в лиге, "league", "world"}}, "world_of", "world_power", "world_rep"}.
    База 255 — «нет данных», такие клубы не считаем; спонсорский договор игра хранит только у белорусских клубов → место в мире пустое."""
    import league_track as LT
    i4 = lambda a: struct.unpack("<i", M.mem(a, 4))[0]
    level = {t: s for v in groups.values() for _, t, s in v}
    league = {t for _, t, _ in groups[ours]}
    rows, clubs = {}, M.club_table()
    byclub = {c: (t, val) for t, (c, val) in more.items()}
    for c in clubs:
        try:
            b = M.mem(c, 0x120)
            g = lambda o: struct.unpack_from("<I", b, o)[0]
            t = M.u32(g(0x68))
            x = M.mem(t + 0x68, 6)
            st = struct.unpack_from("<I", x)[0]
            own = byclub.get(c)
            r = {"rep": struct.unpack_from("<h", x, 4)[0], "balance": i4(g(0x118) + 4) * 1.9 if g(0x118) else None,
                 "base": b[0xEB] if b[0xEB] <= 20 else None, "youth": b[0xE1] if b[0xE1] <= 20 else None,
                 "seats": (LT._seats(c, st) if t == us else M.u32(st + 0x38)) if st else None,
                 "sponsor": i4(g(0x11C) + 4) * 1.9 if g(0x11C) > 0x10000 else None,
                 "power": level.get(t), "squad_value": own[1] * 1.9 if own else None}
            r["club_value"] = r["balance"] + r["squad_value"] if own and r["balance"] is not None else None
            rows[t] = r
        except Exception:
            continue
    _ROWS.clear()
    _ROWS.update({t: r for t, r in rows.items() if t != us})
    out = {}
    for k, mine in rows[us].items():
        if mine is None:
            continue
        near = [r[k] for t, r in rows.items() if t in league and r[k] is not None]
        out[k] = {"avg": round(sum(near) / len(near), 1 if abs(mine) < 1000 else 0), "league": 1 + sum(v > mine for v in near),
                  "world": None if k == "sponsor" else 1 + sum(r[k] is not None and r[k] > mine for r in rows.values())}
    return {"ranks": out, "world_of": len(rows), "sponsor": round(rows[us]["sponsor"] or 0)}


def history():
    """Прошлые сезоны Высшей лиги: сила соперников из записей матчей (strength — наш перевес в %, наша сила — growth.json). → {год: {...}}"""
    g = json.load(open(DATA / "growth.json", encoding="utf-8"))
    days, by = sorted(g), collections.defaultdict(lambda: collections.defaultdict(list))
    for f in (DATA / "match_live").glob("*.json"):
        m = json.load(open(f, encoding="utf-8"))
        d = str(m.get("date") or f.stem)[:10]
        if m.get("comp") != "BLR_HIGHEST" or m.get("strength") is None:
            continue
        ours = g[max((x for x in days if x <= d), default=days[0])]["power"]
        by[d[:4]][m["away"] if m.get("us") == 0 else m["home"]].append(ours / (1 + m["strength"] / 100))
    out = {}
    for y, clubs in sorted(by.items()):
        r = [sum(x) / len(x) for x in clubs.values()]
        ours = g[max(x for x in days if x[:4] == y)]["power"]
        if len(r) >= 10:
            out[y] = {"place": 1 + sum(x > ours for x in r), "league_rivals": round(sum(r) / len(r), 1), "league_power": round((sum(r) + ours) / (len(r) + 1), 1)}
    __import__("safe_json").dump(out, HIST)
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["history"]:
        print(history())
    else:
        M.attach()
        print(now())
        for i, (s, n, _) in enumerate(tops()):
            if i < 15 or n == "Belarus":
                print(f"{i + 1:3} {n:20} {s:.1f}")
