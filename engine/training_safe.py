"""Программы тренировок с учётом травм (21.07.2007): польза навыков в голах (training_goals) при 109 ч и риске не выше заданного (injury_risk).
  python training_safe.py → сравнение старых и новых программ; data/training_safe.json"""
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M             # noqa: E402
import injury_risk as J       # noqa: E402
import training as T          # noqa: E402
import training_goals as G    # noqa: E402

HOURS_MIN, PRICE = 94, 0.004              # верх «средней» нагрузки (правило пользователя); голов за матч за единицу простоя
TYPE_MAX, DAYS_MAX = 2.4, 2.2             # множитель любого вида травм; простой против «спокойной» программы
FLOOR = {"CENTRE BACKS": {"Defending": 14, "Tactics": 12, "Aerobic": 9, "Strength": 5}, "WIDE DEFENCE": {"Defending": 13, "Tactics": 12, "Aerobic": 10, "Strength": 5},
         "CENTRE MID": {"Tactics": 14, "Ball Control": 10, "Aerobic": 9, "Strength": 5}, "WINGER": {"Attacking": 10, "Ball Control": 10, "Aerobic": 10, "Strength": 5, "Tactics": 8},
         "ATTACKERS": {"Shooting": 14, "Attacking": 8, "Ball Control": 9, "Aerobic": 9, "Strength": 5, "Tactics": 8}}


def mark(p, value, table, base, name):
    """Польза минус простой; None — нарушает пределы."""
    h = T.hours(p)
    if h > T.HOURS_TARGET or any(p[k] < v for k, v in FLOOR[name].items()):
        return None
    r = J.risk([p[c] for c in T.CATS], h, table)
    over = max(0.0, max(r[2][k] for k in range(1, 9)) - TYPE_MAX) + max(0.0, r[1] / base - DAYS_MAX) + 0.05 * max(0, HOURS_MIN - h)
    return G.worth(p, value) - PRICE * r[1] / base - 0.05 * over


def best(name, value, table, base, tries=30):
    rnd, top = random.Random(7), None
    cats = [c for c in T.CATS if c != "Goalkeeping"]
    for _ in range(tries):
        p = {c: FLOOR[name].get(c, 0) for c in T.CATS}
        score = mark(p, value, table, base, name)
        for _ in range(3000):
            q = dict(p)
            for _ in range(rnd.randint(1, 3)):
                a = rnd.choice(cats)
                q[a] = max(0, min(20, q[a] + rnd.choice((-3, -2, -1, 1, 1, 2, 3))))
            m = mark(q, value, table, base, name)
            if m is not None and m >= score:
                p, score = q, m
        if top is None or score > top[0]:
            top = (score, p)
    return top[1]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    table = J.kinds()
    base = J.risk([8, 8, 0, 8, 8, 8, 8, 8, 8], 95, table)[1]
    value, out = (G.table_roles() if "--roles" in sys.argv else G.table()), {}      # 22.12.2026: --roles — польза по весам ролей движка
    for name in FLOOR:
        old, new = T.PLAN_V3[name], best(name, value[name], table, base)
        for tag, p in (("было", old), ("стало", new)):
            if not p:
                print(name, "нет решения")
                continue
            r = J.risk([p[c] for c in T.CATS], T.hours(p), table)
            print(f"{name:13} {tag:5} {T.hours(p)} ч {[p[c] for c in T.CATS]} польза {1000 * G.worth(p, value[name]):6.1f} | травм-дней ×{r[1] / base:.1f} мышцы ×{r[2][5]:.1f} сила ×{r[2][3]:.1f} связки ×{r[2][4]:.1f}")
        out[name] = new
    __import__("safe_json").dump(out, HERE.parent / "data" / "training_safe.json")
