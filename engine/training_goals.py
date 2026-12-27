"""Что тренировать по ролям, если считать не уровень, а голы: формула матча (engine_power) + цена навыка в уровне.
  python training_goals.py  → таблица: голов за матч от полной недельной прибавки категории и на единицу нагрузки; сравнение планов PLAN_V3

Недельная прибавка — до +1 пункта навыка при ползунке 20 (0xBC3AB0), пропорционально ползунку. Нагрузка ползунка: Strength и Aerobic 13, Set Pieces 2, остальные 5."""
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import engine_power as P     # noqa: E402
import fmmem as M            # noqa: E402
import training as T         # noqa: E402
import training_value as V   # noqa: E402

DATA = HERE.parent / "data"
ROLES = {"CENTRE BACKS": ("DC",), "WIDE DEFENCE": ("DR", "DL"), "CENTRE MID": ("MC",), "WINGER": ("MR", "ML"), "ATTACKERS": ("FC",)}


def table():
    """{план: {категория: голов за матч от +1 пункта каждому её навыку у одного игрока роли}}"""
    cat = {k: v for k, v in json.load(open(DATA / "training_categories.json", encoding="utf-8")).items() if isinstance(v, list) and not k.startswith("_")}
    b = P.Bench()
    out = {}
    for plan, roles in ROLES.items():
        cost = json.load(open(DATA / "skill_cost.json", encoding="utf-8"))[V.POS[plan]]["cost"]
        out[plan] = {}
        slots = [i for i, (r, _) in enumerate(b.xi) if r in roles]
        for c, skills in cat.items():
            g = 0.0
            for i in slots:
                xi = [(r, copy.deepcopy(p) if k == i else p) for k, (r, p) in enumerate(b.xi)]
                for s in skills:
                    xi[i][1]["attrs"][s] = min(20, (xi[i][1]["attrs"].get(s) or 0) + 1)
                _, e = b._mark(xi)
                g += P.GOAL_EDGE * (e - b.was[1]) + P.GOAL_CA * sum(max(0.0, cost.get(s, 0)) for s in skills) / 10 / 11
            out[plan][c] = g / len(slots)
    return out


PLAN_ROLES = {"CENTRE BACKS": ["DC"], "WIDE DEFENCE": ["DL", "DR"], "CENTRE MID": ["MC"], "WINGER": ["ML", "MR"], "ATTACKERS": ["FC"], "KEEPERS": ["GK"]}


def table_roles():
    """22.12.2026 (пользователь): польза категории — по весам ролей из
    формул полного движка (role_weights.py), а не по упрощённому расчёту 0xA66610. Масштаб (голы за матч) берём из прежней таблицы,
    чтобы цена травм (training_safe.PRICE) сравнивалась так же; меняется распределение между категориями."""
    import role_weights as RW
    cat = {k: v for k, v in json.load(open(DATA / "training_categories.json", encoding="utf-8")).items() if isinstance(v, list) and not k.startswith("_")}
    old, w, out = table(), RW.weights(), {}
    for plan, roles in PLAN_ROLES.items():
        if plan not in old:
            continue
        r = {c: sum(sum((w.get(role) or {}).get(a, 0.0) for a in skills) for role in roles) / len(roles) for c, skills in cat.items()}
        tot_r, tot_o = sum(r.values()) or 1.0, sum(max(0.0, v) for v in old[plan].values())
        out[plan] = {c: tot_o * v / tot_r for c, v in r.items()}
    return out


def worth(plan, t):
    return sum(plan.get(c, 0) / 20 * v for c, v in t.items())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    t = table()
    for plan, v in t.items():
        load = lambda c: V.LOAD.get(c, 5)
        print(plan, "| сейчас даёт", round(1000 * worth(T.PLAN_V3[plan], v), 1), "тысячных гола; нагрузка", sum(T.PLAN_V3[plan][c] * load(c) for c in T.PLAN_V3[plan]))
        for c in sorted(v, key=lambda c: -v[c] / load(c)):
            print(f"    {c:13} ползунок {T.PLAN_V3[plan].get(c, 0):2}  полная прибавка {1000 * v[c]:5.1f}  на единицу нагрузки {1000 * v[c] / load(c):5.2f}")
