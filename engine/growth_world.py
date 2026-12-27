"""Растут ли наши игроки быстрее мира? Два снимка мира (world_snapshot) → прирост уровня наших против ровесников с похожим уровнем и запасом до потолка.
  python growth_world.py [старый] [новый]"""
import struct
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

DIR = HERE.parent / "data" / "world"


def run(old=None, new=None):
    M.attach()
    fs = sorted(p.stem for p in DIR.glob("*.npz"))
    old, new = old or fs[0], new or fs[-1]
    a, b = np.load(DIR / f"{old}.npz"), np.load(DIR / f"{new}.npz")
    u, ia, ib = np.intersect1d(a["uid"], b["uid"], return_indices=True)
    ca, pa, born = a["meta"][ia].T
    up = b["meta"][ib][:, 0] - ca
    age, gap = int(new[:4]) - born, pa - ca
    _, pl = R.squad(reserves=True)
    rows = []
    for p in pl:
        i = np.nonzero(u == struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0])[0]
        if not len(i):
            continue
        i = i[0]
        like = (abs(age - age[i]) <= 1) & (abs(ca - ca[i]) <= 12) & (abs(gap - gap[i]) <= 6)
        like[i] = False
        if like.sum() < 20:
            continue
        rows.append({"name": p["name"], "age": int(age[i]), "ca": int(ca[i]), "gap": int(gap[i]), "up": int(up[i]), "world": round(float(up[like].mean()), 2),
                     "best10": round(float(np.percentile(up[like], 90)), 1), "n": int(like.sum()), "team": p["team"]})
    return old, new, rows


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    old, new, rows = run(*sys.argv[1:3])
    print(old, "→", new)
    for r in sorted(rows, key=lambda r: r["age"]):
        print(f"{r['name'][:22]:22} {r['age']} уровень {r['ca']:3} запас {r['gap']:3} | прирост {r['up']:+d}, ровесники {r['world']:+.2f}, лучшие 10 % {r['best10']:+.1f} (n={r['n']}) {'дубль' if r['team'] else ''}")
    for t, s in (("основной состав", [r for r in rows if not r["team"]]), ("до 25 лет", [r for r in rows if r["age"] <= 25]), ("дубль", [r for r in rows if r["team"]])):
        if s:
            print(t, len(s), "прирост", round(np.mean([r["up"] for r in s]), 2), "ровесники", round(np.mean([r["world"] for r in s]), 2))
