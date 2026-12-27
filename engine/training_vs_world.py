"""Работают ли наши тренировки: рост навыков наших игроков против ровесников того же уровня во всём мире (два снимка world_snapshot).
  python training_vs_world.py [старый] [новый]
29.12.2006, 8 месяцев: позиция, решения, без мяча +11, техника +9, голова +8, скорость +6 (шкала 1..100, 5 = видимый пункт); сила −5, выносливость −5."""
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
    a, b = np.load(DIR / f"{old or fs[0]}.npz"), np.load(DIR / f"{new or fs[-1]}.npz")
    _, ia, ib = np.intersect1d(a["uid"], b["uid"], return_indices=True)
    uid, A, B, ma, mb = a["uid"][ia], a["attrs"][ia].astype(int), b["attrs"][ib].astype(int), a["meta"][ia], b["meta"][ib]
    good, age, ca, D = (A <= 100).all(1) & (B <= 100).all(1), int((old or fs[0])[:4]) - ma[:, 2], ma[:, 0], B - A      # 255 — навык ещё не посчитан игрой
    ours = {struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0] for p in R.squad(reserves=True)[1]}
    me, rows = np.isin(uid, list(ours)), []
    for i in np.nonzero(me & good)[0]:
        s = good & ~me & (abs(age - age[i]) <= 1) & (abs(ca - ca[i]) <= 10) & (D != 0).any(1)
        if s.sum() >= 30:
            rows.append((D[i] - D[s].mean(0), D[i], mb[i, 0] - ca[i] - (mb[s, 0] - ca[s]).mean()))
    d = np.array([r[0] for r in rows])
    return {"from": old or fs[0], "to": new or fs[-1], "players": len(rows), "level": round(float(np.mean([r[2] for r in rows])), 1),
            "skills": {str(k): (round(float(np.mean([r[1][j] for r in rows])), 1), round(float(d[:, j].mean()), 1), round(float(d[:, j].std() / np.sqrt(len(rows))), 1))
                       for j, k in enumerate(a["keys"])}}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run(*sys.argv[1:3])
    print(f"{r['from']} → {r['to']}, игроков {r['players']}, уровень против мира {r['level']:+.1f}")
    for k, (o, d, e) in sorted(r["skills"].items(), key=lambda x: -x[1][1]):
        if abs(d) > 1.5 * e:
            print(f"  {k:15} наши {o:+5.1f}, против мира {d:+5.1f} ± {e}")
