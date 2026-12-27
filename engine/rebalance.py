"""Перебалансируется ли игрок под тренировки (пользователь 16.12).
  python rebalance.py — рост тренируемых и нетренируемых навыков у наших нападающих и защитников между первым и последним снимком"""
import datetime
import glob
import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
ATT = ["Finishing", "Composure", "OffTheBall", "LongShots", "Dribbling", "Technique", "FirstTouch"]
DEF = ["Marking", "Tackling", "Positioning", "Concentration", "Heading"]


def main():
    F = sorted(glob.glob(str(DATA / "attr_snapshots" / "*.json")))
    S = [(Path(f).stem, (lambda d: d.get("players", d))(json.load(open(f, encoding="utf-8")))) for f in F]
    role = {p["name"]: p["best_role"] for p in json.load(open(DATA / "ratings.json", encoding="utf-8"))["players"]}
    tot = {}
    for n in sorted({n for _, P in S for n in P}):
        have = [(d, P[n]) for d, P in S if n in P]
        (d0, a), (d1, b) = have[0], have[-1]
        days = (datetime.date.fromisoformat(d1) - datetime.date.fromisoformat(d0)).days
        r = role.get(n)
        g = "нападающие" if r == "FC" else "защитники" if r in ("DC", "DL", "DR") else None
        if not g or days < 120:
            continue
        ch = lambda ks: sum(b["attrs"][k] - a["attrs"][k] for k in ks) / len(ks)
        x = (ch(ATT), ch(DEF), b["ca"] - a["ca"])
        tot.setdefault(g, []).append(x)
        print(f"{g:11}{n:24}{b['age']} лет, {days} дн.: атака {x[0]:+.1f}, защита {x[1]:+.1f}, уровень {a['ca']} → {b['ca']} (потолок {b['pa']})")
    for g, xs in tot.items():
        print(g, len(xs), "в среднем: атака %+.2f, защита %+.2f, уровень %+.1f" % tuple(sum(x[i] for x in xs) / len(xs) for i in range(3)))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
