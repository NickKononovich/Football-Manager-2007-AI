"""Опыт: помогает ли указание «прессинг» против опасных игроков соперника (01.06.2011).
  python press_trial.py  → что уже видно

По 249 матчам (probe/mark_effect.py) форвард, которого велено прессинговать, бьёт в 1,45 раза чаще, крайний — в 1,9 раза, при равных прежних ударах, уровне и
минуте. Но прессинг ставили как раз опасным, поэтому причина не доказана. Половина матчей внутри страны идёт с указанием, половина — без (по дате,
жребий от неё не зависит); еврокубки — как раньше. Набралось EACH матчей каждого вида и разница больше двух ошибок (или 2·EACH матчей) — остаётся лучшее."""
import json
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
DATA = HERE.parent / "data"
LOG = DATA / "press_trial.json"
EACH = 25
PRESS, MARK, EASY = 0x8, 0x2, 0x20                # auto/tactics.OPP
NAMES = ((0x200, "на слабую ногу"), (PRESS, "прессинг"), (MARK, "плотная опека"), (EASY, "мягкий отбор"))


def _log():
    try:
        return json.load(open(LOG, encoding="utf-8"))
    except Exception:
        return {"matches": {}, "verdict": None}


def arm(day):
    """Прессинговать ли в матче этого дня; записывает жребий."""
    d = _log()
    if day in d["matches"]:
        return d["matches"][day]
    if d.get("verdict") is None:
        try:
            euro = __import__("bans").euro_now() is not False
        except Exception:
            euro = True
        if euro:
            return True                                # еврокубок в опыт не входит
        on = bool(zlib.crc32(day.encode()) & 1)
        d["matches"][day] = on
        v = result(d)
        if v and v["done"]:
            d["verdict"] = v["press"]
            on = d["matches"][day] = v["press"]
        __import__("safe_json").dump(d, LOG)
        return on
    return d["verdict"]


def words(flags):
    return ", ".join(t for f, t in NAMES if flags & f)


def trim(flags, press):
    """Флаги указания с учётом жребия: без прессинга мягкий отбор нужен только при опеке."""
    if press:
        return flags
    flags &= ~PRESS
    return flags if flags & MARK else flags & ~EASY


def result(d=None):
    """Удары соперника за матч с прессингом и без, поправка на разницу уровней и поле. → {n, ratio, err, done, press}"""
    import numpy as np
    d = d or _log()
    rows = []
    for day, on in d["matches"].items():
        p = DATA / "match_live" / f"{day}.json"
        if not p.exists():
            continue
        m = json.load(open(p, encoding="utf-8"))
        last, o, i = m["frames"][-1], 1 - m["us"], m["fields"].index("shots")
        if last["min"] < 85:
            continue
        ca = [[(m["people"].get(str(r[0])) or [0, 0])[1] or 0 for r in last["rows"][s][:11]] for s in (0, 1)]
        if min(map(min, ca)) <= 0:
            continue
        rows.append((float(on), (sum(ca[m["us"]]) - sum(ca[o])) / 110, float(o == 0), sum(r[i] or 0 for r in last["rows"][o])))
    n = [sum(r[0] == a for r in rows) for a in (0.0, 1.0)]
    if min(n) < 8:
        return {"n": n, "done": False}
    a = np.array(rows)
    Z, y = np.c_[np.ones(len(a)), a[:, :3]], a[:, 3]
    b = np.zeros(4)
    b[0] = np.log(y.mean() + 1e-3)
    P = np.diag([0, 0, .5, .5])
    for _ in range(60):
        mu = np.exp(np.clip(Z @ b, -6, 4))
        b = b + np.linalg.solve(Z.T @ (mu[:, None] * Z) + P, Z.T @ (y - mu) - P @ b)
    over = max(1.0, float(((y - mu) ** 2 / mu).sum() / (len(y) - 4)))
    err = float((np.linalg.inv(Z.T @ (mu[:, None] * Z) + P)[1, 1] * over) ** .5)
    done = min(n) >= EACH and (abs(b[1]) >= 2 * err or min(n) >= 2 * EACH)
    return {"n": n, "ratio": round(float(np.exp(b[1])), 2), "err": round(err, 2), "done": done, "press": bool(b[1] < 0)}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(_log().get("verdict"), result())
