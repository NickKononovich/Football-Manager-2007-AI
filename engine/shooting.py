"""Удары в наших записанных матчах (полный расчёт игры): от чего зависит попадание в створ и гол, кто у нас бьёт и как это меняет тактика.
  python shooting.py → data/shooting.json"""
import json
import struct
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import aerial as A           # noqa: E402
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402
import scout as SC           # noqa: E402

DATA = HERE.parent / "data"
SKILLS = ("Finishing", "Composure", "Technique", "LongShots", "Decisions", "OffTheBall", "Anticipation", "Pace", "Acceleration", "Strength", "Heading", "Jumping", "Balance", "Agility", "Concentration")


def people(need, gd):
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
    return who


def slope(rows, key, num, den):
    """Наклон доли num/den по навыку key, взвешенно по den: (на +1 пункт, ошибка)."""
    rows = [r for r in rows if r[den] > 0]
    w = sum(r[den] for r in rows)
    mx, my = sum(r[key] * r[den] for r in rows) / w, sum(r[num] for r in rows) / w
    sxx = sum(r[den] * (r[key] - mx) ** 2 for r in rows)
    b = sum(r[den] * (r[key] - mx) * (r[num] / r[den] - my) for r in rows) / sxx
    return 100 * b, 100 * (my * (1 - my) / sxx) ** 0.5


def volume(rows, key):
    """Ударов за 90 минут на +1 пункт навыка (взвешенно по минутам), с ошибкой."""
    w = sum(r["min"] for r in rows)
    y = lambda r: 90 * r["shots"] / r["min"]
    mx, my = sum(r[key] * r["min"] for r in rows) / w, sum(y(r) * r["min"] for r in rows) / w
    sxx = sum(r["min"] * (r[key] - mx) ** 2 for r in rows)
    b = sum(r["min"] * (r[key] - mx) * (y(r) - my) for r in rows) / sxx
    s2 = sum(r["min"] * (y(r) - my - b * (r[key] - mx)) ** 2 for r in rows) / (len(rows) - 2)
    return b, (s2 / sxx) ** 0.5


def run():
    M.attach()
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    ms = list(A.matches())
    who = people({r[0] for _, m in ms for side in m["frames"][-1]["rows"] for r in side}, gd)
    role = lambda p: max(R.ROLE_POS, key=lambda r: R.familiarity(p["position_raw"], r))
    rows, ours, tac = [], defaultdict(lambda: [0, 0, 0, 0]), defaultdict(lambda: [0, 0, 0, 0])
    for d, m in ms:
        F = {n: i for i, n in enumerate(m["fields"])}
        last, end = m["frames"][-1]["rows"], max(90, m["frames"][-1]["min"])
        for s in (0, 1):
            for k, r in enumerate(last[s]):
                on, off = r[F["on_min"]], r[F["off_min"]]
                played = (off or end) - (on or 0) if k < 11 or on else 0
                sh, st, g = (r[F[x]] or 0 for x in ("shots", "shots_on", "goals"))
                if s == m["us"]:
                    t = tac[m.get("tactic") or "?"]
                    t[0] += sh; t[1] += st; t[2] += g; t[3] += k == 0
                p = who.get(r[0])
                if not p or played < 20:
                    continue
                if s == m["us"]:
                    o = ours[p["name"]]
                    o[0] += sh; o[1] += st; o[2] += g; o[3] += played
                rows.append({"role": role(p), "shots": sh, "on": st, "goals": g, "min": played, "us": s == m["us"], "CA": p["ca"] / 10, **{a: p["attrs"].get(a) or 0 for a in SKILLS}})
    fw = [r for r in rows if r["role"] in ("FC", "AMC", "MR", "ML", "MC")]
    only = [r for r in rows if r["role"] == "FC"]
    res = {"date": gd, "matches": len(ms), "shots": sum(r["shots"] for r in rows), "on": sum(r["on"] for r in rows), "goals": sum(r["goals"] for r in rows),
           "on_target": {a: [round(x, 2) for x in slope(fw, a, "on", "shots")] for a in SKILLS + ("CA",)},
           "goal": {a: [round(x, 2) for x in slope(fw, a, "goals", "shots")] for a in SKILLS + ("CA",)},
           "volume_fc": {a: [round(x, 3) for x in volume(only, a)] for a in SKILLS + ("CA",)},
           "ours": {n: {"shots": a, "on": b, "goals": g, "min": t} for n, (a, b, g, t) in sorted(ours.items(), key=lambda x: -x[1][0]) if a >= 4},
           "tactics": {k: {"matches": n, "shots": a, "on": b, "goals": g} for k, (a, b, g, n) in tac.items()}}
    __import__("safe_json").dump(res, DATA / "shooting.json")
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run()
    print(r["date"], "матчей", r["matches"], "ударов", r["shots"], "в створ", r["on"], "голов", r["goals"])
    for k, t in (("on_target", "в створ, % на +1 пункт"), ("goal", "гол с удара, % на +1 пункт"), ("volume_fc", "ударов форварда за 90′ на +1 пункт")):
        x = sorted(r[k].items(), key=lambda t: -t[1][0] / max(t[1][1], 1e-9))
        print(t, "|", ", ".join(f"{a} {v[0]:+g}±{v[1]:g}" for a, v in x))
    for n, v in list(r["ours"].items())[:14]:
        print(f"   {n:24} ударов {v['shots']:3} в створ {v['on']:3} ({v['on'] / v['shots']:.0%}) голов {v['goals']:2} минут {v['min']}")
    for k, v in r["tactics"].items():
        print("  ", k, v)
