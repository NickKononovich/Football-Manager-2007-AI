"""Рейтинги стран и их высших лиг — для вкладки пульта «Рейтинги» (пользователь 22.12.2026). Только чтение памяти.

Страна: NATION+0xE7 — рейтинг лиги страны (1..20, его двигает и мод M1 league_rating), NATION+0x194/+0x198 — очки УЕФА по сезонам
(только Европа). Высшая лига: из лиг, где играют клубы страны (TEAM+comp), — с наибольшим рейтингом турнира COMP+0x6C; имя — COMP+0x24.
Снимок раз в неделю → data/world_ratings.json {"snaps": [{"date", "rows": {страна: [рейтинг, очки УЕФА за 5 сезонов, лига, рейтинг лиги]}}]},
одинаковые подряд не дублируем.
  python -I world_ratings.py — снять и показать первые 20
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M  # noqa: E402

DATA = HERE.parent / "data"
OUT = DATA / "world_ratings.json"


def _name(p, off):
    for f in (lambda a: M.fm_string(M.u32(a)), lambda a: M.fm_string(a)):
        try:
            s = f(p + off)
            if s and s.isprintable():
                return s
        except Exception:
            continue
    return None


def snapshot():
    import diagnose as D
    import fmlayout as L
    import export_state as E
    comps = {}
    for c in M.club_table():
        try:
            nat = M.u32(c + L.CLUB["nation"])
            ts = D.club_teams(c)
            cp = M.u32(ts[0] + L.TEAM["comp"]) if ts else 0
            if nat and cp:
                comps.setdefault(nat, set()).add(cp)
        except Exception:
            continue
    rows = {}
    for nat, cps in comps.items():
        try:
            name = M.fm_string(nat + 0x20)
            rating = M.mem(nat + 0xE7, 1)[0]
        except Exception:
            continue
        if not name:
            continue
        coef = None
        try:
            n, d = M.mem(nat + 0x198, 1)[0], M.u32(nat + 0x194)
            if 2 <= n <= 30 and d > 0x10000:
                c = struct.unpack(f"<{n}f", M.mem(d, 4 * n))
                if all(0 <= x < 60 for x in c):
                    coef = round(sum(c[:-1][-5:]), 2)
        except Exception:
            pass
        best = None
        for cp in cps:
            try:
                r = M.mem(cp + 0x6C, 1)[0]
            except Exception:
                continue
            if best is None or r > best[0]:
                best = (r, cp)
        top = _name(best[1], 0x24) if best else None
        allc = []
        for cp in cps:
            try:
                allc.append([_name(cp, 0x24) or "?", M.mem(cp + 0x6C, 1)[0]])
            except Exception:
                continue
        rows[name] = [rating, coef, top, best[0] if best else None, sorted(allc, key=lambda t: -t[1])]
    return E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), rows


LIVE = DATA / "uefa_live.json"


def uefa_live(home="Belarus", club="FC Baranovichi"):
    """22.12.2026 (пользователь), формула — data/probe/formula_uefa_coef.json (0xCBE460, EUR_SEEDING).
    Очки страны копятся по ходу сезона в полуочках: EUR_SEEDING+0x58 → записи[+0x5C]: +0 NATION, +0x14 short полуочки, +0x16 байт число
    клубов страны в ЛЧ и Кубке УЕФА; очки сезона = полуочки / (2 · клубов). Основная стадия: победа 4 полуочка, ничья 2, бонус раунда
    плей-офф 2, группа ЛЧ 6; квалификация — вдвое меньше. Сезон закрывается 15 июня: в сумму 5 сезонов уходит самый старый.
    Наш клуб: CLUB+0x1A4 → +0x18 свои очки сезона, +0x19 начислений. → data/uefa_live.json"""
    import export_state as E
    import league_rating as LR
    s = M.fixed("EUR_SEEDING")[0][0]
    if not M.try_mem(s + 0x58, 8):                # 23.12.2026: первый день новой карьеры — записей ещё нет
        return {}
    arr, n = M.u32(s + 0x58), struct.unpack("<h", M.mem(s + 0x5C, 2))[0]
    if not arr or n <= 0:
        return {}
    ns = LR.nations()
    rows = {}
    for i in range(min(n, 80)):
        r = M.u32(arr + 4 * i)
        name = M.fm_string(M.u32(r) + 0x20)
        hp, k = struct.unpack("<h", M.mem(r + 0x14, 2))[0], M.mem(r + 0x16, 1)[0]
        season = round(hp / (2 * k), 3) if k else 0.0
        done = ns.get(name, {}).get("coef", [])[:-1][-5:]
        # 21.12.2026: сезон 2005/06 сыгран до начала карьеры — его очки уже лежат в базе последним числом страны (Италия 15,357, Беларусь 1,333),
        # живой счётчик пуст. Летом 2006 игра берёт их из базы (league_track прошлой карьеры, 12.07.2006). Вкладка показывала всем 0
        now = ns.get(name, {}).get("coef") or [0]
        base = not k and now[-1] > 0
        season = now[-1] if base else season
        rows[name] = {"half": hp, "clubs": k, "base": base, "season": season, "sum5": round(sum(done), 3),
                      "drops": done[0] if len(done) == 5 else 0.0, "after": round(sum(done[1:] if len(done) == 5 else done) + season, 3)}
    need, have, rating = LR.need_points(home)
    h = rows.get(home, {})
    gap = round(max(0.0, need - h.get("after", 0)), 3)
    half_more = -(-gap * 2 * h["clubs"] // 1) if h.get("clubs") else None          # сколько ещё полуочков стране
    c = M.u32(E.find_club(club) + 0x1A4)
    out = {"date": E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), "countries": rows,
           "home": {"name": home, "rating": rating, "need_sum5": need, "after": h.get("after"), "gap": gap,
                    "half_more": int(half_more) if half_more is not None else None,
                    "wins_more": -(-int(half_more or 0) // 4), "per_win": round(4 / (2 * h["clubs"]), 3) if h.get("clubs") else None},
           "club": ({"name": club, "points": struct.unpack("<b", M.mem(c + 0x18, 1))[0], "awards": M.mem(c + 0x19, 1)[0]} if c and M.try_mem(c + 0x18, 2)
                    else {"name": club, "points": 0, "awards": 0})}      # 23.12.2026: у клуба ещё нет записи коэффициента (не играл в еврокубках)
    __import__("safe_json").dump(out, LIVE)
    return out


def run():
    import fmapi
    import league_rating as LR
    ch = LR.leagues_follow()                      # 22.12.2026: все лиги всех стран за рейтингом страны (league_rating.leagues_follow)
    if ch:
        fmapi.log({"type": "system", "text": f"Рейтинги лиг за страной: {len(ch)} изменений", "detail": "; ".join(ch)[:1500]})
    gd, rows = snapshot()
    d = json.load(open(OUT, encoding="utf-8")) if OUT.exists() else {"snaps": []}
    if not d["snaps"] or d["snaps"][-1]["rows"] != rows:
        d["snaps"].append({"date": gd, "rows": rows})
        d["snaps"] = d["snaps"][-200:]
        __import__("safe_json").dump(d, OUT)
    return len(rows)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    print(run(), "стран")
    snap = json.load(open(OUT, encoding="utf-8"))["snaps"][-1]
    for n, v in sorted(snap["rows"].items(), key=lambda t: (-(t[1][0] or 0), t[0]))[:20]:
        print(n, v)
