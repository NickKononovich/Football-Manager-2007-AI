"""Есть ли у каждого навыка свой потенциал? (пользователь 16.12: Scout Engine показывал).
  python skill_potential.py

Если бы он хранился, рядом с игроком лежала бы вторая таблица: ещё ~40 байт, каждый сильно связан со «своим» навыком и не меньше его.
Берём 4 000 игроков, все байты объекта игрока и всех структур, на которые он указывает, и ищем байты-двойники навыков."""
import struct
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402
import scout as SC           # noqa: E402

SIZE, SUB = 0x1C0, 0x120


def main():
    M.attach()
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    allp = list(SC.all_players())
    rng = np.random.default_rng(7)
    pick = [allp[i] for i in rng.choice(len(allp), 9000, replace=False)]
    rows, A, CP = [], [], []
    ptr_ok = {}
    for pv in pick:
        b = M.try_mem(pv, SIZE)
        if not b:
            continue
        ca, pa = struct.unpack_from("<hh", b, 0x14)
        if not 40 <= ca <= 200 or not pa >= ca:
            continue
        try:
            p = R.ES.read_player(pv, gd)
        except Exception:
            continue
        subs = {}
        for o in range(0, SIZE, 4):
            v = struct.unpack_from("<I", b, o)[0]
            if 0x2000000 < v < 0x7FFF0000:
                s = M.try_mem(v, SUB)
                if s:
                    subs[o] = s
                    ptr_ok[o] = ptr_ok.get(o, 0) + 1
        rows.append((b, subs))
        A.append([p["attrs"][k] for k in sorted(p["attrs"])])
        CP.append((ca, pa))
        if len(rows) >= 4000:
            break
    keys = sorted(p["attrs"])
    A, CP = np.array(A, float), np.array(CP, float)
    print("игроков", len(rows), "навыков", len(keys), "структур, на которые указывает игрок:", sum(v > 0.9 * len(rows) for v in ptr_ok.values()))
    An = (A - A.mean(0)) / (A.std(0) + 1e-9)

    def look(name, buf):
        X = np.array(buf, float)
        s = X.std(0)
        ok = s > 0.5
        Xn = (X - X.mean(0)) / (s + 1e-9)
        C = Xn.T @ An / len(X)
        found = []
        for i in np.where(ok)[0]:
            j = int(np.argmax(np.abs(C[i])))
            if abs(C[i, j]) > 0.80:
                found.append((hex(i), keys[j], round(float(C[i, j]), 3), round(float(np.mean(X[:, i] / 5 - A[:, j])), 2)))
        return found
    main_ = look("игрок", [np.frombuffer(r[0], np.uint8) for r in rows])
    print("в самом игроке байтов-двойников навыков:", len(main_), main_[:6])
    for o, n in sorted(ptr_ok.items()):
        if n > 0.9 * len(rows):
            ok = [i for i, r in enumerate(rows) if o in r[1]]
            keep = An.copy()
            f = None
            X = np.array([np.frombuffer(rows[i][1][o], np.uint8) for i in ok], float)
            s = X.std(0)
            C = ((X - X.mean(0)) / (s + 1e-9)).T @ An[ok] / len(ok)
            f = [(hex(i), keys[int(np.argmax(C[i]))], round(float(C[i].max()), 3)) for i in np.where(s > 0.5)[0] if C[i].max() > 0.80]
            names = [x[1] for x in f]
            if f:
                print(f"  структура по +{hex(o)}: двойников {len(f)}, разных навыков {len(set(names))}, повторов {len(names) - len(set(names))}; пример {f[:4]}")
    gap = CP[:, 1] - CP[:, 0]
    print("игроки, у кого уровень = потолок:", int((gap == 0).sum()), "— навыков на 20 у них в среднем", round(float((A[gap == 0] >= 20).sum(1).mean()), 2), ", навыков ниже 10:", round(float((A[gap == 0] < 10).sum(1).mean()), 1), "из", len(keys))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
