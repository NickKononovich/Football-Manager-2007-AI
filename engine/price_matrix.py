"""Ценник игрока по рынку. 17.07.2011 (пользователь).
Оценки игры (PERSON+0x24) всех игроков мира с клубом: уровень × возраст × запас роста, приведённые к репутации НАШЕГО клуба (цена растёт
примерно вдвое на каждую тысячу репутации). Ценник = медиана похожих. Раз в полгода читаем мир заново (6 с).
  python price_matrix.py → таблица и data/price_matrix.json"""
import datetime
import json
import math
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
OUT = HERE.parent / "data" / "price_matrix.json"
FRESH, NEAR = 180, 1500                 # дней до нового чтения; берём клубы не дальше стольких пунктов репутации от нашей
LEVELS, AGES = list(range(100, 171, 10)), [(16, 20), (21, 23), (24, 26), (27, 29), (30, 31), (32, 35)]
MIN_N, STEP_UP = 8, 1.94                # меньше похожих — берём уровень на 5 ниже и дорожаем: +10 уровня — цена ×1,94 (замер 2011)
_MEM = {"key": None, "d": None}


def _world(gd):
    """[(уровень, потолок, возраст, репутация клуба, оценка $)] — у кого до конца контракта больше полугода и кто не в аренде."""
    import fmmem as M
    import scout as SC
    today = datetime.date.fromisoformat(gd)
    now, rep, con, loan, rows = today.year + today.timetuple().tm_yday / 365, {}, {}, set(), []

    def club_rep(c):
        if c not in rep:
            try:
                rep[c] = struct.unpack("<h", M.mem(M.u32(M.u32(c + 0x68)) + 0x6C, 2))[0]
            except Exception:
                rep[c] = -1
        return rep[c]
    for o in M.objects("LOAN_CONTRACT", limit=500000)[0]:
        b = M.try_mem(o, 8)
        if b:
            loan.add(struct.unpack_from("<I", b, 4)[0])
    for o in M.objects("FULL_CONTRACT", limit=500000)[0]:
        b = M.try_mem(o, 0x40)
        if b:
            d, y = struct.unpack_from("<2H", b, 0x20)
            con.setdefault(struct.unpack_from("<I", b, 4)[0], (struct.unpack_from("<I", b, 8)[0], y + d / 365))
    for pv, (uid, ca, pa, t, n) in SC.index().items():
        k = next((k for k in (pv + 0xD4, pv, pv + 4) if k in con), None) if 90 <= ca <= 185 else None
        if k is None or k in loan or con[k][1] - now < 0.6:
            continue
        b = M.try_mem(pv, 0x120)
        if not b:
            continue
        d, y = struct.unpack_from("<2H", b, 0x11C)
        v, r = struct.unpack_from("<i", b, 0x24)[0] * 1.9, club_rep(con[k][0])
        if 1950 < y < today.year and v > 0 and r > 0:
            rows.append((ca, pa, round(now - y - d / 365, 1), r, round(v)))
    return rows


def _slope(rows, rep):
    """Во сколько раз (в логарифме) дорожает такой же игрок на 1000 пунктов репутации — по клубам рядом с нашей."""
    xs = [r for r in rows if r[0] >= 110]
    m = [(1, (c - 130) / 10, ((c - 130) / 10) ** 2, (r - rep) / 1000, max(0, 24 - a)) for c, p, a, r, v in xs]
    import numpy as np
    return float(np.linalg.lstsq(np.array(m, float), np.log([x[4] for x in xs]), rcond=None)[0][3])


def _tag(d, ca, pa, age):
    """Ценник; где похожих мало — от уровня ниже, не дальше 25 пунктов."""
    for i in range(6):
        v, n = _near(d, ca - 5 * i, ca - 5 * i + min(40, max(0, pa - ca)), age)
        if v:
            return round(v * STEP_UP ** (i / 2)), n
    return None, 0


def _near(d, ca, pa, age):
    """Взвешенная медиана похожих: уровень ±4, возраст ±1,5, у молодых — ещё и запас роста ±12. → ($, сколько похожих)"""
    import numpy as np
    if d.get("_np") is None:
        a = np.array(d["rows"], float)
        d["_np"] = (a, np.log(a[:, 4]) + d["slope"] * (d["rep"] - a[:, 3]) / 1000)
    a, lv = d["_np"]
    w = np.exp(-((a[:, 0] - ca) / 4) ** 2 / 2 - ((a[:, 2] - age) / 1.5) ** 2 / 2)
    if age <= 24:
        w = w * np.exp(-(((a[:, 1] - a[:, 0]) - (pa - ca)) / 12) ** 2 / 2)
    n = float(w.sum())
    if n < MIN_N:
        return None, n
    i = np.argsort(lv)
    return round(math.exp(lv[i][np.searchsorted(np.cumsum(w[i]), n / 2)])), n


def _rep():
    import fmmem as M
    import rating as R
    c = R.ES.find_club("FC Baranovichi")
    return struct.unpack("<h", M.mem(M.u32(M.u32(c + 0x68)) + 0x6C, 2))[0]


def data(gd, force=False):
    gd, day = str(gd)[:10], datetime.date.fromisoformat(str(gd)[:10])
    d = _MEM["d"]
    if d is None:
        try:
            d = json.load(open(OUT, encoding="utf-8"))
        except (OSError, ValueError):
            d = None
    rep = _rep()
    if force or not d or not 0 <= (day - datetime.date.fromisoformat(d["date"])).days < FRESH or abs(rep - d["rep"]) >= 150:
        near = [r for r in _world(gd) if abs(r[3] - rep) <= NEAR]
        d = {"date": gd, "rep": rep, "slope": round(_slope(near, rep), 3), "rows": near}
        mid = lambda c, a: _tag(d, c, c + (25 if a[1] <= 23 else 0), sum(a) / 2)
        d["table"] = [{"ca": c, "usd": [mid(c, a)[0] for a in AGES]} for c in LEVELS]
        d["ages"] = [f"{a}–{b}" for a, b in AGES]
        __import__("safe_json").dump({k: v for k, v in d.items() if k != "_np"}, OUT)
    _MEM["d"] = d
    return d


# 22.02.2013 (data/probe/tag_by_role.py, 4 094 игрока уровня 120–175): во сколько раз игра ценит линию против матрицы без позиций — до 23, 24–28, 29 и старше.
# Защитников 24+ мы просили продать на треть дороже рынка, а нападающих и вратарей отдавали дешевле
LINE_K = {"GK": (1.0, 1.35, 1.0), "DEF": (1.15, 0.72, 0.77), "MID": (1.5, 0.96, 1.2), "FC": (1.2, 1.19, 1.12)}


def line_k(p):
    """Поправка ценника на линию и возраст; позиция не известна — 1."""
    role, raw = p.get("role"), p.get("position_raw")
    if role:
        line = role if role in ("GK", "FC") else "DEF" if role in ("DC", "DL", "DR", "SW") else "MID"
    elif raw is not None:
        import rating as R
        f = lambda r: R.familiarity(raw, r)
        line = "GK" if f("GK") >= 0.75 else "DEF" if max(f("DC"), f("DL"), f("DR")) >= 0.9 else "FC" if f("FC") >= 0.9 else "MID"
    else:
        return 1.0
    import numpy as np
    return float(np.interp(p.get("age") or 25, (22, 26, 30), LINE_K[line]))      # плавно: иначе в 24-й день рождения защитник дешевел бы на 37 %


def tag(p, gd):
    """Ценник нашего игрока, $ или None (похожих мало либо чтение не удалось)."""
    try:
        t = _tag(data(gd), p["ca"], max(p["pa"], p["ca"]), p.get("age") or 25)[0]
        return round(t * line_k(p)) if t else t
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": f"Ценник не посчитан: {p.get('name')}", "detail": repr(e)[:150]})
        return None


TAGS = HERE.parent / "data" / "price_tags.json"


def save_tags(pl, gd, days=7):
    """Ценники наших для пульта (вкладка «Трансферы»), раз в неделю."""
    import fmmem as M
    gd = str(gd)[:10]
    try:
        old = json.load(open(TAGS, encoding="utf-8"))["date"]
        if 0 <= (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(old)).days < days:
            return
    except (OSError, ValueError, KeyError):
        pass
    d = data(gd)
    out = [{"name": p["name"], "age": p.get("age"), "ca": p["ca"], "pa": p["pa"], "value": round(struct.unpack("<i", M.mem(p["ptr"] + 0x24, 4))[0] * 1.9), "tag": tag(p, gd)}
           for p in sorted(pl, key=lambda p: -p["ca"]) if (p.get("age") or 0) >= 17]
    __import__("safe_json").dump({"date": gd, "world": d["date"], "rep": d["rep"], "ages": d["ages"], "table": d["table"], "players": out}, TAGS)


if __name__ == "__main__":
    import fmmem as M
    import rating as R
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    gd, pl = R.squad(mode="fast", reserves=True)
    d = data(gd, force="new" in sys.argv)
    print(d["date"], "репутация", d["rep"], "похожих клубов игроков", len(d["rows"]), "на 1000 репутации ×", round(math.exp(d["slope"]), 2))
    print("возраст", *d["ages"], sep="\t")
    for r in d["table"]:
        print(r["ca"], *[f"${v // 1000}к" if v else "—" for v in r["usd"]], sep="\t")
    for p in sorted(pl, key=lambda p: -p["ca"])[:45]:
        v = round(struct.unpack("<i", M.mem(p["ptr"] + 0x24, 4))[0] * 1.9)
        t, n = _tag(d, p["ca"], max(p["pa"], p["ca"]), p["age"])
        print(f"{p['name'][:22]:23}{p['age']:3} {p['ca']}/{p['pa']} оценка {v // 1000:5}к ценник {(t or 0) // 1000:5}к (похожих {n:.0f})")
