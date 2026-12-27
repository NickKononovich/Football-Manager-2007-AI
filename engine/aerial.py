"""Верховая борьба в наших записанных матчах (полный расчёт игры): кто выигрывает верх, от чего это зависит и как нам забивают.
  python aerial.py → data/aerial.json

Верх — поля headers_won / headers_att записи матча. Гол: что выросло у автора и партнёров за кадр, где счёт изменился (ключевая передача, верх, обводка)."""
import glob
import json
import struct
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402
import scout as SC           # noqa: E402

DATA = HERE.parent / "data"


def matches():
    for f in sorted(glob.glob(str(DATA / "match_live" / "*.json"))):
        m = json.load(open(f, encoding="utf-8"))
        if "crash" not in f and len(m.get("frames") or []) >= 20:
            yield Path(f).stem, m


def run():
    import numpy as np
    M.attach()
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    ms = list(matches())
    need = {r[0] for _, m in ms for side in m["frames"][-1]["rows"] for r in side}
    who = {}
    for pv in SC.all_players():
        u = struct.unpack("<i", M.mem(pv + 0xEC, 4))[0]
        if u in need:
            try:
                p = R.ES.read_player(pv, gd)
                p["ca"] = struct.unpack("<h", M.mem(pv + 0x14, 2))[0]
                who[u] = p
            except Exception:
                pass
    role = lambda p: max(R.ROLE_POS, key=lambda r: R.familiarity(p["position_raw"], r))
    X, Y, W, sides, goals, ours = [], [], [], defaultdict(lambda: [0, 0, 0]), [], defaultdict(lambda: [0, 0, 0])
    for d, m in ms:
        F = {n: i for i, n in enumerate(m["fields"])}
        us, last = m["us"], m["frames"][-1]["rows"]
        t = [[sum(r[F[k]] or 0 for r in last[s]) for k in ("headers_won", "headers_att")] for s in (us, 1 - us)]
        sides["мы"][0] += t[0][0]; sides["мы"][1] += t[0][1]; sides["они"][0] += t[1][0]; sides["они"][1] += t[1][1]
        for s in (0, 1):
            for r in last[s]:
                p, w, a = who.get(r[0]), r[F["headers_won"]] or 0, r[F["headers_att"]] or 0
                if s == us and p:
                    o = ours[p["name"]]
                    o[0] += w; o[1] += a; o[2] += 1
                if p and a >= 2:
                    q = p["attrs"]
                    X.append([q.get("Heading", 0), q.get("Jumping", 0), q.get("Strength", 0), role(p) == "DC", role(p) == "FC"]); Y.append(w / a); W.append(a)
        for f0, f1 in zip(m["frames"], m["frames"][1:]):
            for s in (0, 1):
                if f1["score"][s] <= f0["score"][s]:
                    continue
                old = {r[0]: r for r in f0["rows"][s]}
                up = lambda r, k: (r[F[k]] or 0) - ((old.get(r[0]) or [0] * 30)[F[k]] or 0)
                sc = next((r for r in f1["rows"][s] if up(r, "goals") > 0), None)
                kp = [r for r in f1["rows"][s] if up(r, "key_passes") > 0 and (not sc or r[0] != sc[0])]
                nm = lambda r: f"{who[r[0]]['name'].split()[-1]} ({role(who[r[0]])})" if r and r[0] in who else "?"
                goals.append({"date": d, "min": f1["min"], "side": "мы" if s == us else "нам", "scorer": nm(sc), "assist": [nm(r) for r in kp],
                              "header": bool(sc and up(sc, "headers_won") > 0), "run": bool(sc and up(sc, "runs_past") > 0)})
    X, Y, W = np.array(X, float), np.array(Y, float), np.array(W, float)
    Z = np.hstack([np.ones((len(Y), 1)), X])
    sw = np.sqrt(W)[:, None]
    A = (Z * sw).T @ (Z * sw)
    b = np.linalg.solve(A, (Z * sw).T @ (Y * sw[:, 0]))
    s2 = ((Y - Z @ b) ** 2 * W).sum() / (len(Y) - Z.shape[1])
    se = np.sqrt(np.diag(np.linalg.inv(A)) * s2)
    names = ["", "Heading", "Jumping", "Strength", "ЦЗ", "форвард"]
    res = {"date": gd, "matches": len(ms), "duels": int(W.sum()), "share": {k: round(v[0] / max(1, v[1]), 3) for k, v in sides.items()},
           "per_point": {names[i]: [round(100 * b[i], 2), round(100 * se[i], 2)] for i in range(1, 6)},
           "ours": {n: {"won": w, "att": a, "games": g, "share": round(w / a, 2)} for n, (w, a, g) in sorted(ours.items(), key=lambda t: -t[1][1]) if a >= 8}, "goals": goals}
    __import__("safe_json").dump(res, DATA / "aerial.json")
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run()
    print(r["date"], "матчей", r["matches"], "верховых", r["duels"], "выигрываем", r["share"])
    print("на пункт навыка, % выигранных:", r["per_point"])
    for n, v in list(r["ours"].items())[:16]:
        print(f"   {n:24} {v['won']}/{v['att']} = {v['share']:.0%}")
    for s in ("нам", "мы"):
        g = [x for x in r["goals"] if x["side"] == s]
        print(s, "голов", len(g), "| верхом", sum(x["header"] for x in g), "| после обводки", sum(x["run"] for x in g), "| с передачи", sum(bool(x["assist"]) for x in g))
    for x in [x for x in r["goals"] if x["side"] == "нам"]:
        print("  ", x["date"], f"{x['min']}′", x["scorer"], "←", ", ".join(x["assist"]) or "—", "верхом" if x["header"] else "", "обводка" if x["run"] else "")
