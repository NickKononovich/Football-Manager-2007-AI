"""Прибавляет ли команде слабый край соперника: голы и удары команды от разницы на краях при равной силе состава (08.02.2012).
  python flank_team.py → data/flank_team.json
Отдельный крайний против слабого защитника делает больше (flank_edge), но команда могла просто меньше играть через центр. Здесь — вся команда:
итог за матч = a + b1·(разница уровня состава) + b2·дома + b3·(перевес на краях) + b4·(перевес в центре атаки)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import aerial as A           # noqa: E402
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402
import shooting as S         # noqa: E402

DATA = HERE.parent / "data"
edge = lambda w, d: w["Pace"] + w["Dribbling"] - d["Pace"] - d["Tackling"]


def run():
    import numpy as np
    M.attach()
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    ms = list(A.matches())
    who = S.people({r[0] for _, m in ms for side in m["frames"][-1]["rows"] for r in side}, gd)
    rows = []
    for d, m in ms:
        F, last = {n: i for i, n in enumerate(m["fields"])}, m["frames"][-1]["rows"]
        first = m["frames"][0]["rows"]
        if any(len(first[s]) < 11 or sum(r[0] in who for r in first[s][:11]) < 7 for s in (0, 1)):
            continue
        p = [[who.get(r[0]) for r in first[s][:11]] for s in (0, 1)]
        ca = [np.mean([q["ca"] for q in p[s] if q]) for s in (0, 1)]
        for s in (0, 1):
            me, op = p[s], p[1 - s]
            if not all((me[5], me[6], op[1], op[2], me[9], me[10], op[3], op[4])):
                continue
            a = lambda q: q["attrs"]
            wing = (edge(a(me[5]), a(op[2])) + edge(a(me[6]), a(op[1]))) / 2
            mid = np.mean([edge(a(x), a(y)) for x in (me[9], me[10]) for y in (op[3], op[4])])
            tot = lambda k: sum(r[F[k]] or 0 for r in last[s])
            rows.append((ca[s] - ca[1 - s], s == 0, wing, mid, tot("goals"), tot("shots"), tot("shots_on"), s == m["us"], d))
    X = np.array([[1, r[0] / 10, r[1], r[2] / 5, r[3] / 5] for r in rows], float)
    res = {"date": gd, "rows": len(rows), "corr_wing_ca": round(float(np.corrcoef(X[:, 1], X[:, 3])[0, 1]), 2), "links": {}}
    for part, keep in (("обе команды", [True] * len(rows)), ("мы", [r[7] for r in rows]), ("после 07.2009", [r[8] >= "2009-07-01" for r in rows])):
        k = np.array(keep, bool)
        for n, c in (("голы", 4), ("удары", 5), ("в створ", 6)):
            y, x = np.array([r[c] for r in rows], float)[k], X[k]
            b, *_ = np.linalg.lstsq(x, y, rcond=None)
            e = y - x @ b
            se = np.sqrt(np.diag(np.linalg.inv(x.T @ x)) * (e @ e) / (len(y) - x.shape[1]))
            res["links"][f"{part}: {n}"] = {t: [round(float(b[i]), 3), round(float(se[i]), 3)] for t, i in (("уровень +10", 1), ("края +5", 3), ("центр +5", 4))} | {"n": int(k.sum())}
    __import__("safe_json").dump(res, DATA / "flank_team.json")
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run()
    print(r["date"], "команд-матчей", r["rows"], "связь края и уровня", r["corr_wing_ca"])
    for n, v in r["links"].items():
        print(f"  {n:26}", v)
