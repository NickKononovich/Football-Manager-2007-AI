"""Какие тренировки выгоднее на каждой позиции: цена навыков (skill_cost.py) на единицу нагрузки (у Strength и Aerobic ползунок весит 13, у прочих 5, стандарты 2).
  python training_value.py — сравнить планы PLAN_V3: сколько уровня «стоит» полная прибавка недели

Недельная прибавка навыка растёт с уровнем категории и с потолком не сверяется (0xBC3AB0), поэтому при равной нагрузке выгоднее категории с дорогими навыками."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import training as T         # noqa: E402

DATA = HERE.parent / "data"
LOAD = {"Strength": 13, "Aerobic": 13, "Set Pieces": 2}
POS = {"ATTACKERS": "нападающий", "CENTRE BACKS": "центральный защитник", "CENTRE MID": "центральный полузащитник", "KEEPERS": "вратарь",
       "WIDE DEFENCE": "крайний защитник", "WINGER": "крайний полузащитник"}


def values(pos):
    cost = json.load(open(DATA / "skill_cost.json", encoding="utf-8"))[pos]["cost"]
    cat = json.load(open(DATA / "training_categories.json", encoding="utf-8"))
    return {k: sum(max(0.0, cost.get(a, 0)) for a in v) for k, v in cat.items() if isinstance(v, list) and not k.startswith("_")}


def gain(plan, val):
    """Условная польза: уровень категории 0..20 × цена её навыков / 20."""
    return sum(plan.get(k, 0) / 20 * v for k, v in val.items())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for s, pos in POS.items():
        v, p = values(pos), T.scaled_plan(s, 0)
        print(f"{s}: польза {gain(p, v):.2f}, нагрузка {T.hours(p)} ч, план {p}")
        print("   на единицу нагрузки:", {k: round(x / LOAD.get(k, 5), 2) for k, x in sorted(v.items(), key=lambda t: -t[1] / LOAD.get(t[0], 5))})
