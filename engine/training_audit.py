"""Аудит расписаний v3 по карте игры «категория → атрибуты» (data/training_categories.json, таблица 0x15EA160).

Ценность категории для расписания = Σ весов ролей (rating.WEIGHTS) по атрибутам категории (каждый атрибут категории
получает одинаковую прибавку от уровня, 0xBC3AB0). Цена очка ползунка — из формулы нагрузки (0xBD5E50): 13 для
Strength/Aerobic, 5 для прочих, 2 для Set Pieces. Акценты пользователя (14.12): ЦЗ — защита/сила/отбор/атлетика,
нападающим защита не нужна, вся команда — плотная, тактическая, физически мощная, сильное завершение.
Ничего не пишет в игру. CLI: python training_audit.py → data/training_audit.json
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "fmhook"), os.path.join(HERE, "..")]
import rating as R
import training as T

COST = {c: (13 if c in ("Strength", "Aerobic") else 2 if c == "Set Pieces" else 5) for c in T.CATS}
CMAP = json.load(open(os.path.join(HERE, "..", "data", "training_categories.json"), encoding="utf-8"))
EMPH = {"*": {"Strength": 1.3, "Aerobic": 1.2, "Tactics": 1.2, "Shooting": 1.1},
        "CENTRE BACKS": {"Defending": 1.4, "Strength": 1.2, "Attacking": 0.5, "Shooting": 0.3},
        "ATTACKERS": {"Defending": 0.0, "Shooting": 1.4}}


def roles_of(schedule):
    return [r for r, s in T.ROLE_SCHEDULE_V3.items() if s == schedule]


def value(schedule):
    roles = roles_of(schedule)
    v = {}
    for c in T.CATS:
        tot = 0.0
        for r in roles:
            w = R.WEIGHTS[R.ROLE_WEIGHTS[r]]
            tot += sum(w.get(a, 0) for a in CMAP[c])
        v[c] = tot / max(len(roles), 1)
        v[c] *= EMPH["*"].get(c, 1.0) * EMPH.get(schedule, {}).get(c, 1.0)
    return v


def recommend(schedule, src=0):
    """Ползунки ∝ √(ценность/цена); пол физики 12 (команда физически мощная), стандарты ≤ 8 (Crossing — 1 из 5
    атрибутов категории); масштаб — максимальный при W ≤ предела типа (иначе игра срежет последние категории)."""
    v = value(schedule)
    eff = {c: (v[c] / COST[c]) ** 0.5 for c in T.CATS}
    top = max(eff.values()) or 1
    base = {c: (0 if v[c] == 0 else 20 * eff[c] / top) for c in T.CATS}
    base["Goalkeeping"] = 0
    cap = T.W_MAX.get(src, 785) - 2

    def shaped(f):
        pl = {c: min(20, int(x * f)) for c, x in base.items()}
        for c in ("Strength", "Aerobic"):
            pl[c] = max(pl[c], min(12, int(12 * f)))
        pl["Set Pieces"] = min(pl["Set Pieces"], 8)
        return pl
    f = 0.3
    while f < 3 and T.workload(shaped(f + 0.01)) <= cap:
        f += 0.01
    return shaped(f)


if __name__ == "__main__":
    out = {}
    print("Категория".ljust(13) + "".join(n[:11].rjust(13) for n in T.PLAN_V3))
    recs = {n: recommend(n) for n in T.PLAN_V3}
    cur = {n: T.scaled_plan(n, 0) for n in T.PLAN_V3}
    for c in T.CATS:
        print(c[:12].ljust(13) + "".join(f"{cur[n][c]:>5d} → {recs[n][c]:<5d}" for n in T.PLAN_V3))
    print("W".ljust(13) + "".join(f"{T.workload(cur[n]):>5d} → {T.workload(recs[n]):<5d}" for n in T.PLAN_V3))
    for n in T.PLAN_V3:
        out[n] = {"current": cur[n], "recommended": recs[n], "value": {k: round(x, 1) for k, x in value(n).items()}}
    json.dump(out, open(os.path.join(HERE, "..", "data", "training_audit.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
