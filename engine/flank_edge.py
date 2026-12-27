"""Стоит ли атаковать слабый край соперника: наши и чужие крайние против защитников напротив, по записанным матчам (полный расчёт игры).
  python flank_edge.py → data/flank_edge.json

Пара: крайний полузащитник (место 5 — справа, 6 — слева) против защитника напротив (MR играет против DL — место 2, ML против DR — место 1).
Отдача крайнего за 90 минут: ключевые передачи + обводки + удары. Ищем связь с разницей навыков (скорость, дриблинг против скорости, отбора, позиции)."""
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
PAIRS = ((5, 2), (6, 1))
X = {"скорость − скорость": lambda w, d: w["Pace"] - d["Pace"], "ускорение − ускорение": lambda w, d: w["Acceleration"] - d["Acceleration"],
     "дриблинг − отбор": lambda w, d: w["Dribbling"] - d["Tackling"], "скорость + дриблинг − скорость − отбор": lambda w, d: w["Pace"] + w["Dribbling"] - d["Pace"] - d["Tackling"],
     "выбор позиции защитника": lambda w, d: -d["Positioning"], "уровень − уровень": lambda w, d: w["ca"] / 5 - d["ca"] / 5,
     "сам крайний: скорость + дриблинг": lambda w, d: w["Pace"] + w["Dribbling"]}


def run():
    import numpy as np
    M.attach()
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    ms = list(A.matches())
    who = S.people({r[0] for _, m in ms for side in m["frames"][-1]["rows"] for r in side}, gd)
    rows = []
    for d, m in ms:
        F = {n: i for i, n in enumerate(m["fields"])}
        last, end = m["frames"][-1]["rows"], max(90, m["frames"][-1]["min"])
        for s in (0, 1):
            for w, b in PAIRS:
                r, q = last[s][w], last[1 - s][b]
                if r[0] not in who or q[0] not in who:
                    continue
                mins = min(r[F["off_min"]] or end, q[F["off_min"]] or end)
                full = r[F["off_min"]] or end
                if mins < 45:
                    continue
                out = sum(r[F[k]] or 0 for k in ("key_passes", "runs_past", "shots")) * 90 / full
                a, c = ({**who[u]["attrs"], "ca": who[u]["ca"]} for u in (r[0], q[0]))
                rows.append((out, a, c, (q[F["rating"]] or 0), s == m["us"]))
    y = np.array([r[0] for r in rows], float)
    res = {"date": gd, "pairs": len(rows), "mean": round(float(y.mean()), 2), "links": {}}
    for n, f in X.items():
        x = np.array([f(r[1], r[2]) for r in rows], float)
        sxx = ((x - x.mean()) ** 2).sum()
        b = ((x - x.mean()) * (y - y.mean())).sum() / sxx
        s2 = ((y - y.mean() - b * (x - x.mean())) ** 2).sum() / (len(y) - 2)
        res["links"][n] = [round(float(b), 3), round(float((s2 / sxx) ** 0.5), 3)]
    __import__("safe_json").dump(res, DATA / "flank_edge.json")
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run()
    print(r["date"], "пар крайний — защитник:", r["pairs"], "отдача в среднем", r["mean"])
    for n, (b, e) in sorted(r["links"].items(), key=lambda t: -abs(t[1][0] / t[1][1])):
        print(f"  {n:40} {b:+.3f} ± {e:.3f}  ({abs(b / e):.1f} ошибки)")
