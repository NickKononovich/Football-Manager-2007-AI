"""Сколько уровня (CA) «стоит» пункт навыка на каждой позиции (пользователь 16.12).
  python skill_cost.py → data/skill_cost.json

Уровень игры = взвешенная сумма навыков, веса зависят от позиции. Восстанавливаем их по игрокам мира, у которых позиция одна: линейная подгонка CA по 47 навыкам
(внутренняя шкала 1..100). Половина игроков — подгонка, половина — проверка."""
import json
import struct
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmlayout as L         # noqa: E402
import fmmem as M            # noqa: E402
import scout as SC           # noqa: E402

OUT = HERE.parent / "data" / "skill_cost.json"
KEYS = sorted(L.ATTR)
MAIN = {"нападающий": "ST", "центральный защитник": "D", "центральный полузащитник": "M", "вратарь": "GK"}
WIDE = {"крайний защитник": {"D", "WB"}, "крайний полузащитник": {"M", "AM"}}      # только край: сторона R или L есть, C нет


def main():
    M.attach()
    R_, S_ = L.ROLES, L.SIDES
    X, y, g, pa = [], [], [], []
    names = {v: k for k, v in MAIN.items()}
    for pv in SC.all_players():
        b = M.try_mem(pv, 0xC0)
        if not b:
            continue
        ca, p = struct.unpack_from("<hh", b, 0x14)
        if not 30 <= ca <= 200:
            continue
        raw = M.try_mem(struct.unpack_from("<I", b, L.PLAYER["playing_data"])[0], 0x6C)
        if not raw:
            continue
        pos = raw[L.POSITIONS_OFF:L.POSITIONS_OFF + 24]
        good = [R_[i] for i in range(9) if pos[i] >= 15]
        side = {S_[i]: pos[9 + i] for i in range(3)}
        edge = max(side["R"], side["L"]) >= 15 and side["C"] < 12
        wide = next((n for n, rs in WIDE.items() if good and edge and set(good) <= rs), None)
        if wide:
            X.append([L.inner(raw[L.ATTR[k]]) for k in KEYS] + [1])
            y.append(ca)
            pa.append(p)
            g.append(wide)
            continue
        if len(good) != 1 or good[0] not in names:
            continue
        if good[0] in ("D", "M") and not (pos[9 + S_.index("C")] >= 15 and all(pos[9 + i] < 12 for i in range(3) if S_[i] != "C")):
            continue
        X.append([L.inner(raw[L.ATTR[k]]) for k in KEYS] + [1])
        y.append(ca)
        pa.append(p)
        g.append(names[good[0]])
    X, y, g, pa = np.array(X, float), np.array(y, float), np.array(g), np.array(pa)
    res = {}
    for n in list(MAIN) + list(WIDE):
        ix = np.where(g == n)[0]
        tr, te = ix[::2], ix[1::2]
        w, *_ = np.linalg.lstsq(X[tr], y[tr], rcond=None)
        e = X[te] @ w - y[te]
        res[n] = {"n": len(ix), "error": round(float(np.abs(e).mean()), 2), "r2": round(1 - float((e ** 2).mean() / y[te].var()), 4),
                  "cost": {k: round(float(v) * 5, 2) for k, v in sorted(zip(KEYS, w), key=lambda t: -t[1])}}          # за один пункт на экране
        c = list(res[n]["cost"].items())
        print(f"{n}: игроков {len(ix)}, ошибка подгонки {res[n]['error']} пункта, R² {res[n]['r2']}\n   дорогие: {c[:14]}\n   дешёвые: {c[-12:]}")
        print("   защита:", {k: res[n]["cost"][k] for k in ("Marking", "Tackling", "Positioning", "Heading")}, "удар:", {k: res[n]["cost"][k] for k in ("Finishing", "Composure", "OffTheBall")})
    __import__("safe_json").dump(res, OUT)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
