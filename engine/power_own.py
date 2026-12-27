"""Проверка мерки силы на НАШИХ матчах, сыгранных полным движком (архив data/match_live): чужие матчи игра может считать упрощённо.
  python power_own.py → data/power_weights.json, если новая мерка лучше уровня

Роли раздельно (центральный и крайний защитник, центр поля, фланг, форвард). Веса — по всему миру (attr_effect.collect), проверка — оценки наших и соперников
в записанных матчах, отклонение от среднего своей команды и линии в этом матче."""
import glob
import json
import struct
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import attr_effect as A      # noqa: E402
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402
import scout as SC           # noqa: E402

DATA = HERE.parent / "data"
OUT = DATA / "power_weights.json"
GROUP = {"GK": "GK", "DC": "DC", "DL": "DLR", "DR": "DLR", "DMC": "MC", "MC": "MC", "ML": "MLR", "MR": "MLR", "AMC": "MC", "FC": "FC"}
LINE = {"GK": "GK", "DC": "D", "DLR": "D", "MC": "M", "MLR": "M", "FC": "F"}
SLOTS = ["GK", "DR", "DL", "DC", "DC", "MR", "ML", "MC", "MC", "FC", "FC"]


def world():
    """Игроки мира с ролью, а не только линией."""
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    out = []
    for pv in SC.all_players():
        ca = struct.unpack("<h", M.mem(pv + 0x14, 2))[0]
        team = M.u32(pv + 0x38)
        if not team or ca < 40:
            continue
        try:
            s = R.season_stats(pv)
            if not s or (s.get("starts") or 0) + (s.get("subs") or 0) < A.GAMES or not s.get("avg_rating"):
                continue
            p = R.ES.read_player(pv, gd)
        except Exception:
            continue
        role = max(R.ROLE_POS, key=lambda r: R.familiarity(p["position_raw"], r))
        out.append({"team": team, "g": GROUP[role], "avg": s["avg_rating"], "attrs": p["attrs"], "ca": ca})
    return out


def center(X, ids):
    g = defaultdict(list)
    for i, k in enumerate(ids):
        g[k].append(i)
    X = np.array(X, float)
    keep = np.zeros(len(X), bool)
    for v in g.values():
        if len(v) >= 2:
            X[v] -= X[v].mean(axis=0)
            keep[v] = True
    return X, keep


def fit(rows, keys, lam=8):
    X, keep = center([[r["attrs"][k] for k in keys] + [r["ca"]] for r in rows], [r["team"] for r in rows])
    y, _ = center([[r["avg"]] for r in rows], [r["team"] for r in rows])
    X, y = X[keep], y[keep, 0]
    s = X.std(axis=0) + 1e-9
    w = np.linalg.solve((X / s).T @ (X / s) + lam * np.eye(X.shape[1]) * len(X) * 0.01, (X / s).T @ y) / s
    return w, int(keep.sum())


def own(keys):
    """Оценки в записанных матчах: [(группа, ключ команды-матча-линии, оценка, качества, уровень)]."""
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    ms = [json.load(open(p, encoding="utf-8")) for p in sorted(glob.glob(str(DATA / "match_live" / "????-??-??.json")))]
    need = {u for d in ms for u in d["people"]}
    who = {}
    for pv in SC.all_players():
        u = str(M.u32(pv + 0xEC))
        if u in need:
            try:
                who[u] = (R.ES.read_player(pv, gd)["attrs"], struct.unpack("<h", M.mem(pv + 0x14, 2))[0])
            except Exception:
                continue
    out = []
    for d in ms:
        i = {k: n for n, k in enumerate(d["fields"])}
        for t in (0, 1):
            slots = d["slots"] if isinstance(d["slots"], list) and len(d["slots"]) == 11 else SLOTS
            for n, r in enumerate(d["frames"][-1]["rows"][t][:11]):
                u = str(r[0])
                if u in who and r[i["rating"]] and (r[i["off_min"]] or 90) >= 45:
                    g = GROUP.get(slots[n], "MC")
                    out.append({"g": g, "key": (d["date"], t, LINE[g]), "rating": r[i["rating"]], "attrs": who[u][0], "ca": who[u][1]})
    return out, len(ms)


def main():
    M.attach()
    w = world()
    keys = sorted(w[0]["attrs"])
    mine, n = own(keys)
    print("игроков мира", len(w), "| наших матчей", n, "оценок", len(mine))
    W = {}
    for g in ("GK", "DC", "DLR", "MC", "MLR", "FC"):
        rs = [r for r in w if r["g"] == g]
        W[g], k = fit(rs, keys)
        print(g, k, sorted(((a, round(float(b) * 5, 2)) for a, b in zip(keys, W[g])), key=lambda t: -abs(t[1]))[:7])
    new = [float(np.dot([r["attrs"][k] for k in keys] + [r["ca"]], W[r["g"]])) for r in mine]
    # разные группы внутри линии имеют разный ноль → выравниваем по среднему мира в группе
    base = {g: float(np.mean([np.dot([r["attrs"][k] for k in keys] + [r["ca"]], W[g]) for r in w if r["g"] == g][:4000])) for g in W}
    new = [v - base[r["g"]] for v, r in zip(new, mine)]
    for title, sel in (("все полевые", lambda r: r["g"] != "GK"), ("защита", lambda r: LINE[r["g"]] == "D"), ("середина", lambda r: LINE[r["g"]] == "M"), ("нападение", lambda r: r["g"] == "FC")):
        ix = [i for i, r in enumerate(mine) if sel(r)]
        Z, keep = center([[mine[i]["rating"], mine[i]["ca"], new[i]] for i in ix], [mine[i]["key"] for i in ix])
        Z = Z[keep]
        c = lambda a, b: float(np.corrcoef(Z[:, a], Z[:, b])[0, 1])
        print(f"{title:12} оценок {len(Z):4}: уровень {c(0, 1):+.3f}, новая мерка {c(0, 2):+.3f}  (случайность ±{1 / len(Z) ** 0.5:.3f})")
    # между командами: у кого сумма мерки больше, тот и выиграл?
    json.dump({"keys": keys + ["CA"], "weights": {g: [float(x) for x in v] for g, v in W.items()}, "base": base}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
