"""Какая мерка силы лучше угадывает оценку игрока: уровень (CA), наши веса ролей (role_score) или веса по измерению (attr_effect)?
  python power_test.py → data/power_test.json

Игроки мира, от 12 матчей; сравнение внутри команды и линии. Половина команд — подобрать веса, другая половина — проверить (иначе самообман)."""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import attr_effect as A      # noqa: E402
import fmmem as M            # noqa: E402

OUT = HERE.parent / "data" / "power_test.json"


def centered(rows, f):
    """Отклонения от среднего своей команды и линии."""
    g = defaultdict(list)
    for i, r in enumerate(rows):
        g[(r["team"], r["line"])].append(i)
    x = np.array([f(r) for r in rows], float)
    keep = np.zeros(len(rows), bool)
    for ids in g.values():
        if len(ids) >= 2:
            x[ids] -= x[ids].mean(axis=0)
            keep[ids] = True
    return x, keep


def corr(a, b):
    return float(np.corrcoef(a, b)[0, 1])


def main():
    M.attach()
    gd, rows = A.collect()
    keys = sorted(rows[0]["attrs"])
    res = {"date": gd, "players": len(rows), "lines": {}}
    for line in ("вратарь", "защита", "полузащита", "нападение"):
        rs = [r for r in rows if r["line"] == line]
        test = np.array([hash(r["team"]) // 64 % 2 == 0 for r in rs])
        y, keep = centered(rs, lambda r: r["avg"])
        ca, _ = centered(rs, lambda r: r["ca"])
        X, _ = centered(rs, lambda r: [r["attrs"][k] for k in keys])
        tr, te = keep & ~test, keep & test
        Z = np.column_stack([X, ca])
        def fit(Q, lam):
            return np.linalg.solve(Q[tr].T @ Q[tr] + lam * np.eye(Q.shape[1]) * len(Q[tr]) * 0.01, Q[tr].T @ y[tr])
        w_attr, w_both = fit(X, 5), fit(Z, 5)
        out = {"n_train": int(tr.sum()), "n_test": int(te.sum()), "CA": round(corr(ca[te], y[te]), 3), "качества": round(corr(X[te] @ w_attr, y[te]), 3),
               "качества+CA": round(corr(Z[te] @ w_both, y[te]), 3), "weights": {k: round(float(v), 4) for k, v in sorted(zip(keys + ["CA"], w_both), key=lambda t: -abs(t[1]))[:16]}}
        res["lines"][line] = out
        res["lines"][line]["full"] = {k: float(v) for k, v in zip(keys + ["CA"], w_both)}
        print(line, {k: v for k, v in out.items() if k != "full"})
    __import__("safe_json").dump(res, OUT)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
